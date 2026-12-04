# Carga do grupo do historico das habilidades das vagas do Telegram (2026-12-04): le os pontos ja gravados de
# vis_statis_skill_line_chart (skill, total), soma os totais de cada habilidade sem olhar mes, ddd nem senioridade, e grava
# no jn_grouper um unico grupo de VisEntityStatisSkillHistory (parentName vis_statis_skill_history, childName
# vis_statis_skill_line_chart, parentJson {"source": "telegram"}) cujos children sao as habilidades, a mais elencada
# primeiro (empate pelo nome), cada uma um texto JSON {"skill": s, "total": n} (numeros como o Gson os escreve, 11.0).
# Desde 2026-12-04 (grafico "Skills mais pedidas nas vagas" da tela Curiosidades) grava tambem um segundo grupo do mesmo
# pai, childName vis_telegram_position, cujo unico child e o texto JSON dos contadores {"JAVA": 44306.0, ...}, o formato
# que JnBusinessGetGrouperCharts le por id.
# E o que VisBusinessRecalculateSkillStatistics (VisStatisSkillHistoryGroup) grava a cada carga do Telegram depois deste
# commit; os dados ja carregados so entram por esta carga. Uma vaga tem cada habilidade uma vez so, entao o total conta
# cada vaga uma vez por habilidade.
# Idempotente: recalcula o grupo do zero e o sobrescreve. Nao depende de deploy: a API antiga nao le este grupo.
# Ids calculados como o framework (CcpEntity.calculateId), o mesmo calculo dos scripts 59, 129 e 146.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 161-historico-das-habilidades.py
#      ou: ES_DESTINO_AUTH=<valor> python 161-historico-das-habilidades.py [destino]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://localhost:9200)
# Imprime so contagens e as 20 habilidades mais elencadas.
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PARENT_NAME = "vis_statis_skill_history"
CHILD_NAME = "vis_statis_skill_line_chart"
COUNTERS_CHILD_NAME = "vis_telegram_position"
GROUPER_INDEX = "jn_grouper"
SOURCE = "telegram"

target_url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:9210"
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


def ccp_sha1(text):
    # BigInteger com sinal, em hexadecimal, sem os zeros a esquerda (CcpHashDecorator.asString)
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return format(int.from_bytes(digest, "big", signed=True), "x")


def ccp_id(primary_key):
    values = [str(primary_key[name]) for name in sorted(primary_key)]
    return ccp_sha1(", ".join(values))


def scroll(index, body):
    status, page = call("POST", "/" + index + "/_search?scroll=5m", body)
    if status != 200:
        print("falha ao ler", index, status, page.get("error", {}).get("type"))
        sys.exit(1)
    while page["hits"]["hits"]:
        for hit in page["hits"]["hits"]:
            yield hit
        status, page = call("POST", "/_search/scroll", {"scroll": "5m", "scroll_id": page["_scroll_id"]})
    call("DELETE", "/_search/scroll", {"scroll_id": page["_scroll_id"]})


def child_text(skill, total):
    # o mesmo texto do asUgglyJson do Java (Gson): chaves em ordem alfabetica, sem espacos, numeros como 11.0
    return json.dumps({"skill": skill, "total": float(total)}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


points = 0
total_by_skill = {}
for hit in scroll(CHILD_NAME, {"size": 5000, "_source": ["skill", "total"]}):
    source = hit["_source"]
    skill, total = source.get("skill"), source.get("total")
    if not skill or total is None:
        continue
    points += 1
    total_by_skill[skill] = total_by_skill.get(skill, 0) + int(total)

ranking = sorted(total_by_skill.items(), key=lambda item: (-item[1], item[0]))
children = [child_text(skill, total) for skill, total in ranking]
parent_json = {"source": SOURCE}
parent_id = ccp_id(parent_json)
group_id = ccp_id({"parentId": parent_id, "parentName": PARENT_NAME, "childName": CHILD_NAME})
group = {
    "parentId": parent_id,
    "parentName": PARENT_NAME,
    "childName": CHILD_NAME,
    "parentJson": parent_json,
    "child": children,
    "childCount": len(children),
}
# o texto do asUgglyJson do Java (Gson): chaves em ordem alfabetica, numeros como 44306.0
counters_text = json.dumps({skill: float(total) for skill, total in total_by_skill.items()}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
counters_children = [counters_text]
counters_group_id = ccp_id({"parentId": parent_id, "parentName": PARENT_NAME, "childName": COUNTERS_CHILD_NAME})
counters_group = dict(group, childName=COUNTERS_CHILD_NAME, child=counters_children, childCount=1)

failures = 0
checked = True
for some_group_id, some_group in ((group_id, group), (counters_group_id, counters_group)):
    path = "/" + GROUPER_INDEX + "/_doc/" + urllib.parse.quote(some_group_id, safe="")
    status, answer = call("PUT", path + "?refresh=true", some_group)
    if status not in (200, 201):
        failures += 1
        print("falha ao gravar o grupo", some_group["childName"], status, answer.get("error", {}).get("type"))
    status, written = call("GET", path)
    if not (status == 200 and written.get("_source", {}).get("child") == some_group["child"]):
        checked = False
        failures += 1

print("destino:", target_url)
print("pontos lidos de %s: %d" % (CHILD_NAME, points))
print("habilidades no grupo (children): %d" % len(children))
print("grupos %s e %s conferidos: %s" % (group_id, counters_group_id, "sim" if checked else "NAO"))
print("habilidades mais elencadas:")
for position, (skill, total) in enumerate(ranking[:20], start=1):
    print("  %2d %-30s %7d vagas" % (position, skill, total))
if failures:
    print("FALHAS:", failures)
    sys.exit(1)
print("OK")
