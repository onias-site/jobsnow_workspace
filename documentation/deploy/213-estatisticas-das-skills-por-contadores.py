# Estatisticas das skills por contadores do jn_grouper (2026-12-21). Cada vis_telegram_position salva conta na hora em 4
# tipos de grupo (childName vis_telegram_position), e cada vis_job_posting inserida gera a sua vis_telegram_position. Com
# isso saem as tabelas vis_statis_skill_line_chart e vis_statis_skill_pie_chart (esta continua so como nome de grupo), o
# campo statisSkillLineChart de vis_telegram_position e os grupos antigos (childName ou parentName
# vis_statis_skill_line_chart).
# Ordem em producao:
#   1. --posicoes   ANTES do deploy dos consumidores (ate la ninguem escreve em vis_telegram_position em producao, entao
#                   nao e preciso parar nada): reindexa vis_telegram_position sem o campo statisSkillLineChart;
#   2. deploy do cron e, por ele, VisBusinessRecalculateSkillStatistics (cria os grupos novos; as telas seguem nos antigos);
#   3. deploy de consumidores e vis;
#   4. pelo cron: VisBusinessLoadTheJobPostingsInTheSkillStatistics, VisBusinessRecalculateSkillStatistics e
#      VisBusinessRecalculateSkillRanking (retroativo das vagas ainda gravadas);
#   5. --conferir   compara cada grupo novo com o antigo (so le);
#   6. --eliminar   apaga os grupos antigos e as duas tabelas, so se houver snapshot SUCCESS das ultimas 36 h com elas e se
#                   todo grupo antigo tiver o seu novo;
#   7. invalidar o CDN de /statistics/skills/*.
# Idempotente. Imprime so contagens.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 213-estatisticas-das-skills-por-contadores.py -Argumentos "--posicoes"
#      ou: ES_DESTINO_AUTH=<valor> python 213-... [destino] --posicoes|--conferir|--eliminar [--sem-snapshot]
#      --sem-snapshot so para o ES local (descartavel).
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

POSITIONS = "vis_telegram_position"
TEMPORARY = "vis_telegram_position_reindexacao_213"
REMOVED_FIELD = "statisSkillLineChart"
OLD_CHILD = "vis_statis_skill_line_chart"
REMOVED_INDICES = ["vis_statis_skill_line_chart", "vis_statis_skill_pie_chart"]
PARENTS = ["vis_statis_skill", "vis_statis_skill_pie_chart", "vis_statis_skill_all_regions", "vis_statis_skill_history"]
COPIED_SETTINGS = ("number_of_shards", "number_of_replicas", "max_result_window", "refresh_interval")
REPOSITORY = "jobsnow-backup"

options = [argument for argument in sys.argv[1:] if argument.startswith("--")]
arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
skip_snapshot = "--sem-snapshot" in options
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=300) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def expect(answer, what):
    status, body = answer
    if status not in (200, 201):
        raise SystemExit("falhou: %s (%s %s)" % (what, status, (body.get("error") or {}).get("type") if isinstance(body.get("error"), dict) else ""))
    return body


def count(index, query=None):
    call("POST", "/" + index + "/_refresh")
    status, answer = call("POST", "/" + index + "/_count", {"query": query or {"match_all": {}}})
    return answer.get("count", -1) if status == 200 else -1


def run_task(path, body, what):
    task = expect(call("POST", path + ("&" if "?" in path else "?") + "wait_for_completion=false", body), what)["task"]
    while True:
        answer = expect(call("GET", "/_tasks/" + task), what)
        if answer.get("completed"):
            break
        time.sleep(2)
    call("DELETE", "/.tasks/_doc/" + task)
    response = answer.get("response", {})
    if response.get("failures") or answer.get("error"):
        raise SystemExit("falhou: %s (%d falhas)" % (what, len(response.get("failures", []))))
    return response


def require_snapshot(indices):
    if skip_snapshot:
        print("snapshot: conferencia pulada (--sem-snapshot)")
        return
    body = expect(call("GET", "/_snapshot/" + REPOSITORY + "/_all"), "ler os snapshots")
    limit = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=36)).timestamp() * 1000
    recent = [s for s in body.get("snapshots", []) if s.get("state") == "SUCCESS" and s.get("start_time_in_millis", 0) >= limit
              and set(indices) <= set(s.get("indices", []))]
    if not recent:
        raise SystemExit("sem snapshot SUCCESS das ultimas 36 h com %s: nada feito" % ", ".join(indices))
    print("snapshot %s" % recent[-1]["snapshot"])


def positions():
    status, body = call("GET", "/" + POSITIONS + "/_mapping")
    temporary_count = count(TEMPORARY)
    if status == 200:
        mapping = body[POSITIONS]["mappings"]
        has_field = REMOVED_FIELD in mapping["properties"]
        if not has_field and temporary_count < 0:
            print("%s ja nao tem %s: nada a fazer (%d documentos)" % (POSITIONS, REMOVED_FIELD, count(POSITIONS)))
            return
        if not has_field:
            raise SystemExit("%s existe com %d documentos e %s com %d: confira a copia de volta a mao" % (TEMPORARY, temporary_count, POSITIONS, count(POSITIONS)))
    else:
        raise SystemExit("%s nao existe no destino (temporario: %d documentos)" % (POSITIONS, temporary_count))
    require_snapshot([POSITIONS])
    settings = expect(call("GET", "/" + POSITIONS + "/_settings"), "ler as configuracoes")[POSITIONS]["settings"]["index"]
    settings = {name: settings[name] for name in COPIED_SETTINGS if name in settings}
    aliases = expect(call("GET", "/" + POSITIONS + "/_alias"), "ler os aliases")[POSITIONS]["aliases"]
    del mapping["properties"][REMOVED_FIELD]
    before = count(POSITIONS)
    if temporary_count >= 0:
        expect(call("DELETE", "/" + TEMPORARY), "apagar o temporario de uma tentativa anterior")
    expect(call("PUT", "/" + TEMPORARY, {"settings": settings, "mappings": mapping}), "criar o temporario")
    run_task("/_reindex?refresh=true", {"source": {"index": POSITIONS, "size": 5000, "_source": {"excludes": [REMOVED_FIELD]}},
                                        "dest": {"index": TEMPORARY}}, "copiar para o temporario")
    copied = count(TEMPORARY)
    if copied != before or count(POSITIONS) != before:
        raise SystemExit("copia com %d de %d documentos: indice mantido" % (copied, before))
    expect(call("DELETE", "/" + POSITIONS), "apagar o indice antigo")
    expect(call("PUT", "/" + POSITIONS, {"settings": settings, "mappings": mapping, "aliases": aliases}), "recriar o indice (documentos em %s)" % TEMPORARY)
    run_task("/_reindex?refresh=true", {"source": {"index": TEMPORARY, "size": 5000}, "dest": {"index": POSITIONS}},
             "copiar de volta (documentos em %s)" % TEMPORARY)
    after = count(POSITIONS)
    if after != before:
        raise SystemExit("copia de volta com %d de %d: os documentos estao em %s" % (after, before, TEMPORARY))
    expect(call("DELETE", "/" + TEMPORARY), "apagar o temporario")
    print("%s sem %s: %d documentos antes, %d depois" % (POSITIONS, REMOVED_FIELD, before, after))


def scan_groups(child_name):
    query = {"bool": {"filter": [{"terms": {"parentName": PARENTS}}, {"term": {"childName": child_name}}]}}
    body = expect(call("POST", "/jn_grouper/_search?scroll=2m", {"size": 2000, "query": query, "_source": ["parentName", "parentId", "child"]}), "ler os grupos")
    groups = {}
    while body["hits"]["hits"]:
        for hit in body["hits"]["hits"]:
            source = hit["_source"]
            groups[(source["parentName"], source["parentId"])] = source["child"]
        body = expect(call("POST", "/_search/scroll", {"scroll": "2m", "scroll_id": body["_scroll_id"]}), "ler os grupos")
    call("DELETE", "/_search/scroll", {"scroll_id": body["_scroll_id"]})
    return groups


def key_of(child):
    if "yearMonth" in child:
        return child["yearMonth"]
    if "year" in child:
        return "%d%02d" % (child["year"], child["month"])
    return child["skill"]


def check():
    call("POST", "/jn_grouper/_refresh")
    old_groups, new_groups = scan_groups(OLD_CHILD), scan_groups(POSITIONS)
    missing = 0
    for parent in PARENTS:
        kind = {key: child for key, child in old_groups.items() if key[0] == parent}
        equal = more = less = absent = 0
        for key, children in kind.items():
            if key not in new_groups:
                absent += 1
                continue
            old = {key_of(json.loads(child)): int(json.loads(child)["total"]) for child in children}
            new = json.loads(new_groups[key][0])
            new.pop("total", None)
            if new == old:
                equal += 1
            elif all(new.get(name, 0) >= total for name, total in old.items()):
                more += 1
            else:
                less += 1
        missing += absent
        total_new = sum(1 for key in new_groups if key[0] == parent)
        print("%s\tantigos %d\tnovos %d\tiguais %d\tcom mais vagas %d\tcom menos vagas %d\tsem o novo %d" % (parent, len(kind), total_new, equal, more, less, absent))
    return len(old_groups), missing


def eliminate():
    present = [index for index in REMOVED_INDICES if count(index) >= 0]
    old_query = {"bool": {"should": [{"term": {"parentName": OLD_CHILD}}, {"term": {"childName": OLD_CHILD}}], "minimum_should_match": 1}}
    old_count = count("jn_grouper", old_query)
    if not present and old_count == 0:
        print("nada a eliminar")
        return
    if present:
        require_snapshot(present + ["jn_grouper"])
    old_groups, missing = check()
    # um grupo antigo sem o novo so e aceito como sobra de um anuncio que ja nao esta no indice
    if missing > old_groups * 0.001:
        raise SystemExit("%d grupos antigos sem o novo: rode VisBusinessRecalculateSkillStatistics antes" % missing)
    response = run_task("/jn_grouper/_delete_by_query?conflicts=proceed&refresh=true", {"query": old_query}, "apagar os grupos antigos")
    print("grupos antigos: %d, apagados %s, restam %d" % (old_count, response.get("deleted"), count("jn_grouper", old_query)))
    for index in present:
        documents = count(index)
        expect(call("DELETE", "/" + index), "apagar " + index)
        print("%s apagado (%d documentos)" % (index, documents))


ACTIONS = {"--posicoes": positions, "--conferir": check, "--eliminar": eliminate}
chosen = [ACTIONS[option] for option in options if option in ACTIONS]
if len(chosen) != 1:
    raise SystemExit("informe um de --posicoes, --conferir ou --eliminar")
chosen[0]()
