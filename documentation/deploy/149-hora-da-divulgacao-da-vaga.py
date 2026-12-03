# Hora da divulgacao da vaga nos grupos (2026-12-02). A vaga (vis_position e a gemea vis_inactive_position) ganha o campo
# publishingHour, inteiro de 0 a 23 (hora de Sao Paulo), escolhido na aba Opcoes do cadastro quando "Permitir que esta
# vaga seja divulgada diariamente ..." esta marcada; padrao 10. O job jobsnow-publicacao-das-vagas passa de "todo dia as
# 10:00" para "de hora em hora" e publica so as vagas daquela hora.
#
# O que faz, nos dois indices:
#   1. PUT _mapping com publishingHour {"type": "integer"} (o mapeamento e strict: sem isso, toda escrita de vaga com o
#      campo falha);
#   2. update_by_query: as vagas ja gravadas sem o campo recebem publishingHour = 10 (a hora em que sempre foram
#      publicadas). O codigo ja le a vaga sem o campo como 10; o script so deixa os dados iguais ao que a tela mostra.
# Idempotente (o mapeamento igual e aceito de novo; a vaga que ja tem o campo nao e tocada). Confere: nenhuma vaga sem o
# campo no fim. Imprime so contagens.
#
# Ordem: rode ANTES do deploy de vis, consumidores e cron (o codigo novo grava o campo). Depois do deploy do cron, o job
# roda de hora em hora (script 32).
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -X utf8 149-hora-da-divulgacao-da-vaga.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\149-hora-da-divulgacao-da-vaga.py
#      destino padrao: tunel de producao (http://127.0.0.1:9210); para o ES local, http://127.0.0.1:9200
import json
import os
import sys
import urllib.error
import urllib.request

INDEXES = ["vis_position", "vis_inactive_position"]
FIELD = "publishingHour"
DEFAULT_HOUR = 10

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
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


def without_the_field(index):
    query = {"query": {"bool": {"must_not": {"exists": {"field": FIELD}}}}}
    status, answer = call("POST", "/%s/_count" % index, query)
    return answer.get("count", -1) if status == 200 else -1


status, cluster = call("GET", "/")
print("destino:", target_url, cluster.get("cluster_name"))
failures = 0
for index in INDEXES:
    status, answer = call("GET", "/%s/_mapping" % index)
    if status == 404:
        print(index, ": indice nao existe, pulado")
        continue
    status, answer = call("PUT", "/%s/_mapping" % index, {"properties": {FIELD: {"type": "integer"}}})
    if status != 200:
        print(index, ": FALHA no mapeamento", json.dumps(answer)[:300])
        failures += 1
        continue
    before = without_the_field(index)
    update = {
        "query": {"bool": {"must_not": {"exists": {"field": FIELD}}}},
        "script": {"source": "ctx._source.%s = params.hour" % FIELD, "params": {"hour": DEFAULT_HOUR}, "lang": "painless"},
    }
    status, answer = call("POST", "/%s/_update_by_query?refresh=true&conflicts=proceed" % index, update)
    after = without_the_field(index)
    ok = status == 200 and after == 0 and not answer.get("failures")
    print(index, ": mapeamento ok; sem o campo antes:", before, "atualizadas:", answer.get("updated"), "sem o campo depois:", after,
          "" if ok else "FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
