# Carga dos grupos da evolucao das habilidades em todas as regioes e senioridades (2026-12-02): le os pontos ja gravados
# de vis_statis_skill_line_chart (skill, ddd, seniority, yearMonth, total), soma os totais de cada habilidade por mes,
# sem olhar ddd nem senioridade, e grava no jn_grouper, para cada habilidade, o grupo de VisEntityStatisSkillAllRegions
# (parentName vis_statis_skill_all_regions, childName vis_statis_skill_line_chart, parentJson {"skill": ...}) cujos
# children sao os meses da habilidade em ordem, cada um um texto JSON {"month": m, "total": n, "year": a} (numeros como o Gson os escreve, 11.0).
# E o que VisBusinessRecalculateSkillStatistics (VisStatisSkillAllRegionsGroups) grava a cada carga do Telegram depois
# deste commit; os dados ja carregados so entram por esta carga. Uma vaga tem cada habilidade uma vez so, entao a soma
# conta cada vaga uma vez por habilidade.
# Idempotente: recalcula cada grupo do zero e o sobrescreve; apaga os grupos de habilidade sem ponto (so os grupos de
# vis_statis_skill_all_regions sao tocados). Nao depende de deploy: a API antiga nao le estes grupos.
# Ids calculados como o framework (CcpEntity.calculateId: SHA-1 dos valores da chave em ordem de nome, escrito por
# CcpHashDecorator.asString), o mesmo calculo dos scripts 59 e 129.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 146-evolucao-das-habilidades-em-todas-as-regioes.py
#      ou: ES_DESTINO_AUTH=<valor> python 146-evolucao-das-habilidades-em-todas-as-regioes.py [destino]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://localhost:9200)
# Imprime so contagens e as habilidades com mais vagas.
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PARENT_NAME = "vis_statis_skill_all_regions"
CHILD_NAME = "vis_statis_skill_line_chart"
GROUPER_INDEX = "jn_grouper"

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


def path_of(group_id):
    return "/" + GROUPER_INDEX + "/_doc/" + urllib.parse.quote(group_id, safe="")


def child_text(year_month, total):
    # o mesmo texto do asUgglyJson do Java (Gson): chaves em ordem alfabetica, sem espacos, numeros como 2026.0
    child = {"year": float(year_month[:4]), "month": float(year_month[4:]), "total": float(total)}
    return json.dumps(child, sort_keys=True, separators=(",", ":"))


points = 0
totals_by_skill = {}
for hit in scroll(CHILD_NAME, {"size": 5000, "_source": ["skill", "yearMonth", "total"]}):
    source = hit["_source"]
    skill, year_month, total = source.get("skill"), source.get("yearMonth"), source.get("total")
    if not skill or not year_month or total is None:
        continue
    points += 1
    months = totals_by_skill.setdefault(skill, {})
    months[year_month] = months.get(year_month, 0) + int(total)

expected = {}
failures = 0
batch = []


def flush():
    global failures
    if not batch:
        return
    body = "".join(batch).encode("utf-8")
    request = urllib.request.Request(target_url + "/_bulk", data=body, method="POST")
    request.add_header("Content-Type", "application/x-ndjson")
    if auth:
        request.add_header("Authorization", auth)
    with opener.open(request, timeout=300) as response:
        answer = json.loads(response.read())
    if answer.get("errors"):
        for item in answer["items"]:
            if item["index"].get("error"):
                failures += 1
                print("falha ao gravar um grupo:", item["index"]["error"].get("type"))
    batch.clear()


for skill, months in totals_by_skill.items():
    parent_id = ccp_id({"skill": skill})
    group_id = ccp_id({"parentId": parent_id, "parentName": PARENT_NAME, "childName": CHILD_NAME})
    children = [child_text(year_month, months[year_month]) for year_month in sorted(months)]
    expected[group_id] = children
    group = {
        "parentId": parent_id,
        "parentName": PARENT_NAME,
        "childName": CHILD_NAME,
        "parentJson": {"skill": skill},
        "child": children,
        "childCount": len(children),
    }
    batch.append(json.dumps({"index": {"_index": GROUPER_INDEX, "_id": group_id}}) + "\n")
    batch.append(json.dumps(group) + "\n")
    if len(batch) >= 1000:
        flush()
flush()

# os grupos de habilidades que nao tem mais ponto
deleted = 0
old_groups = {"size": 1000, "_source": False, "query": {"term": {"parentName": PARENT_NAME}}}
for hit in list(scroll(GROUPER_INDEX, old_groups)):
    if hit["_id"] in expected:
        continue
    status, _ = call("DELETE", path_of(hit["_id"]))
    if status == 200:
        deleted += 1
    elif status != 404:
        failures += 1
        print("falha ao apagar um grupo", status)
call("POST", "/" + GROUPER_INDEX + "/_refresh")

# confere todos os grupos por multi-get
checked = 0
ids = list(expected)
for start in range(0, len(ids), 1000):
    status, answer = call("POST", "/" + GROUPER_INDEX + "/_mget", {"ids": ids[start:start + 1000]})
    for doc in answer.get("docs", []):
        if doc.get("found") and doc["_source"].get("child") == expected[doc["_id"]]:
            checked += 1
        else:
            failures += 1

print("destino:", target_url)
print("pontos lidos de %s: %d" % (CHILD_NAME, points))
print("habilidades (grupos gravados): %d" % len(expected))
print("meses gravados (children): %d" % sum(len(children) for children in expected.values()))
print("grupos antigos apagados: %d" % deleted)
print("grupos conferidos: %d de %d" % (checked, len(expected)))
ranking = sorted(totals_by_skill.items(), key=lambda item: -sum(item[1].values()))[:10]
print("habilidades com mais vagas:")
for skill, months in ranking:
    print("  %-30s %6d vagas em %3d meses" % (skill, sum(months.values()), len(months)))
if failures:
    print("FALHAS:", failures)
    sys.exit(1)
print("OK")
