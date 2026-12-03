# Vagas do /salvarVaga publicadas de minuto em minuto (2026-12-03): o vis_job_posting deixa de ser filho do grupo de uma
# hora (vis_virtual_job_posting_hour, publicado pelo job jobsnow-vagas-do-bot-por-hora) e passa a ser filho do grupo de um
# minuto (vis_virtual_job_posting_minute, parentJson {"day": yyyyMMdd, "minute": 0 a 1439}, no maximo 10 vagas por
# minuto). O minuto e sorteado antes da gravacao, pelo menos 10 minutos a frente, e fica no registro (publishingDay,
# publishingMinute). Quem publica e VisBusinessPublishJobPostingsOfTheMinute, na fila de mesmo nome, que o Cloud
# Scheduler alimenta a cada minuto (script 153); ele tira dos grupos os filhos que publicou.
#
# Este script:
#   1. acrescenta publishingDay (keyword) e publishingMinute (integer) ao mapeamento de vis_job_posting (strict: sem eles
#      a gravacao pela fila falha);
#   2. (sem --so-mapeamento) leva as vagas que esperam nos grupos de hora ainda nao publicados (a hora do grupo depois da
#      hora atual) para os grupos de minuto, a partir do primeiro minuto daquela hora, 10 por minuto; grava o minuto no
#      registro e apaga o grupo de hora. Os grupos de hora ja publicados (passados) tambem sao apagados.
# Idempotente: rodar de novo nao acha mais grupo de hora.
# Ordem: (a) ANTES do deploy dos consumidores, so o mapeamento (--so-mapeamento); (b) DEPOIS do deploy dos consumidores,
# o script inteiro (antes dele, o consumidor antigo ainda grava nos grupos de hora). O job jobsnow-vagas-do-bot-por-hora
# pode continuar no ar ate (b): o que ele publicar sai dos grupos de hora antes da migracao.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 152-vagas-do-salvar-vaga-por-minuto.py -Argumentos --so-mapeamento  (a)
#      powershell -File com-tunel-de-producao.ps1 -Script 152-vagas-do-salvar-vaga-por-minuto.py  (b)
#      ou: ES_DESTINO_AUTH=<valor> python 152-vagas-do-salvar-vaga-por-minuto.py [destino] [--so-mapeamento]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, dias, horas, minutos e ids; nao imprime textos.
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

JOB_POSTING_INDEX = "vis_job_posting"
GROUPER_INDEX = "jn_grouper"
HOUR_PARENT = "vis_virtual_job_posting_hour"
MINUTE_PARENT = "vis_virtual_job_posting_minute"
MOST_JOB_POSTINGS_A_MINUTE = 10

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
only_mapping = "--so-mapeamento" in sys.argv
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# America/Sao_Paulo nao tem horario de verao desde 2019
SAO_PAULO = datetime.timezone(datetime.timedelta(hours=-3))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    # o tunel IAP as vezes deixa uma conexao pendurada: cada chamada tem prazo e e repetida (todas idempotentes)
    for attempt in range(6):
        try:
            with opener.open(request, timeout=120) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            if attempt == 5:
                raise
            print("chamada", method, path[:80], "falhou (", error, "); repetindo", flush=True)
            time.sleep(10)


def ccp_sha1(text):
    # BigInteger com sinal, em hexadecimal, sem os zeros a esquerda (CcpHashDecorator.asString)
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return format(int.from_bytes(digest, "big", signed=True), "x")


def ccp_id(primary_key):
    values = [str(primary_key[name]) for name in sorted(primary_key)]
    return ccp_sha1(", ".join(values))


def group_id_of(parent_name, child_name, parent_id):
    return ccp_id({"parentId": parent_id, "parentName": parent_name, "childName": child_name})


def path_of(index, document_id):
    return "/" + index + "/_doc/" + urllib.parse.quote(document_id, safe="")


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))

status, answer = call("PUT", "/" + JOB_POSTING_INDEX + "/_mapping",
                      {"properties": {"publishingDay": {"type": "keyword"}, "publishingMinute": {"type": "integer"}}})
print("mapeamento de", JOB_POSTING_INDEX, ":", "ok" if status == 200 else "FALHOU %s %s" % (status, answer))
if status != 200:
    sys.exit(1)
if only_mapping:
    sys.exit(0)

call("POST", "/" + GROUPER_INDEX + "/_refresh")
status, found = call("POST", "/" + GROUPER_INDEX + "/_search",
                     {"size": 1000, "query": {"bool": {"filter": [{"term": {"parentName": HOUR_PARENT}}, {"term": {"childName": JOB_POSTING_INDEX}}]}}})
if status != 200:
    print("FALHOU a busca dos grupos de hora", status, found)
    sys.exit(1)
hour_groups = found["hits"]["hits"]
now = datetime.datetime.now(SAO_PAULO)
current_hour = now.replace(minute=0, second=0, microsecond=0)
print("grupos de hora:", len(hour_groups))

# os grupos de minuto lidos ou escritos nesta execucao: parent_id -> lista de filhos
minute_groups = {}


def children_of_the_minute(parent_id):
    if parent_id not in minute_groups:
        status, stored = call("GET", path_of(GROUPER_INDEX, group_id_of(MINUTE_PARENT, JOB_POSTING_INDEX, parent_id)))
        minute_groups[parent_id] = list(stored["_source"].get("child") or []) if status == 200 else []
    return minute_groups[parent_id]


failures = 0
moved = 0
for hit in sorted(hour_groups, key=lambda h: (h["_source"]["parentJson"]["day"], int(h["_source"]["parentJson"]["hour"]))):
    source = hit["_source"]
    day = source["parentJson"]["day"]
    hour = int(source["parentJson"]["hour"])
    group_moment = datetime.datetime.strptime(day, "%Y%m%d").replace(hour=hour, tzinfo=SAO_PAULO)
    children = source.get("child") or []
    pending = group_moment > current_hour
    if pending:
        minute_moment = group_moment
        for child_text in children:
            while True:
                minute_day = minute_moment.strftime("%Y%m%d")
                minute = minute_moment.hour * 60 + minute_moment.minute
                parent_json = {"day": minute_day, "minute": minute}
                parent_id = ccp_id(parent_json)
                minute_children = children_of_the_minute(parent_id)
                if len(minute_children) < MOST_JOB_POSTINGS_A_MINUTE:
                    break
                minute_moment += datetime.timedelta(minutes=1)
            if child_text not in minute_children:
                minute_children.append(child_text)
            group = {"parentId": parent_id, "parentName": MINUTE_PARENT, "childName": JOB_POSTING_INDEX,
                     "parentJson": parent_json, "child": minute_children, "childCount": len(minute_children)}
            status, answer = call("PUT", path_of(GROUPER_INDEX, group_id_of(MINUTE_PARENT, JOB_POSTING_INDEX, parent_id)), group)
            ok = status in (200, 201)
            record_id = json.loads(child_text).get("id", "")
            if ok and record_id:
                status, answer = call("POST", "/" + JOB_POSTING_INDEX + "/_update/" + urllib.parse.quote(record_id, safe=""),
                                      {"doc": {"publishingDay": minute_day, "publishingMinute": minute}})
                # 404: a vaga ja expirou; o filho fica no grupo e a publicacao o ignora
                ok = status in (200, 404)
            failures += 0 if ok else 1
            moved += 1 if ok else 0
            print("%s %02dh -> %s %02d:%02d  %s  %s" % (day, hour, minute_day, minute // 60, minute % 60, record_id, "ok" if ok else "FALHOU"))
    if failures:
        continue
    status, answer = call("DELETE", path_of(GROUPER_INDEX, hit["_id"]))
    print("grupo de hora %s %02dh (%s, %d vagas) apagado: %s" % (day, hour, "pendente" if pending else "ja publicado", len(children), status))

print("vagas levadas aos grupos de minuto:", moved)
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
