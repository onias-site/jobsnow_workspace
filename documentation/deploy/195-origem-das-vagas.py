# Origem das vagas (2026-12-16): o campo obrigatorio source do vis_job_posting (automation, bot, endpoint, rankingsScreen
# ou none). Na ordem:
#   1. mapeamento: acrescenta source (keyword), como no arquivo de criacao do local, e confere que ficou igual ao arquivo;
#   2. carga: as vagas sem source (as gravadas antes) recebem "none", por update_by_query.
# Rodar ANTES do deploy dos consumidores, do cron e da API vis (o codigo novo exige o campo) e DE NOVO logo depois (as vagas
# que o codigo antigo gravou no meio tambem recebem "none"). Sem --gravar so mostra o que mudaria. Idempotente.
# Uso: python -I 195-origem-das-vagas.py [destino] [--gravar]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210, pelo com-tunel-de-producao.ps1; local: http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
write = "--gravar" in sys.argv[1:]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CREATE = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "vis", "database", "elasticsearch",
                      "scripts", "entities", "create", "vis_job_posting")
INDEX = "vis_job_posting"
FIELD = "source"
OLD_JOB_POSTINGS = "none"
WITHOUT_SOURCE = {"bool": {"must_not": [{"exists": {"field": FIELD}}]}}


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


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
with open(CREATE, encoding="utf-8") as source:
    expected = json.load(source)["mappings"]["properties"]
status, mapping = call("GET", "/%s/_mapping" % INDEX)
properties = mapping[INDEX]["mappings"].get("properties", {})
failures = 0
if FIELD not in properties and not write:
    print("mapeamento: %s.%s a acrescentar" % (INDEX, FIELD))
if FIELD not in properties and write:
    status, answer = call("PUT", "/%s/_mapping" % INDEX, {"properties": {FIELD: expected[FIELD]}})
    print("mapeamento: %s.%s acrescentado (%s)" % (INDEX, FIELD, status))
    status, mapping = call("GET", "/%s/_mapping" % INDEX)
    properties = mapping[INDEX]["mappings"].get("properties", {})
if FIELD in properties:
    same = properties == expected
    failures += 0 if same else 1
    print("mapeamento: %s igual ao do local: %s" % (INDEX, same))

call("POST", "/%s/_refresh" % INDEX)
status, count = call("POST", "/%s/_count" % INDEX, {"query": WITHOUT_SOURCE})
missing = count.get("count", 0)
print("vagas sem %s: %d" % (FIELD, missing))
if write and missing:
    body = {"query": WITHOUT_SOURCE, "script": {"lang": "painless", "source": "ctx._source.%s = params.value" % FIELD,
                                                "params": {"value": OLD_JOB_POSTINGS}}}
    status, answer = call("POST", "/%s/_update_by_query?refresh=true&conflicts=proceed" % INDEX, body)
    print("carga: %s atualizadas com '%s' (%s), falhas %d" % (answer.get("updated"), OLD_JOB_POSTINGS, status, len(answer.get("failures", []))))
    failures += 0 if status == 200 and not answer.get("failures") else 1
    status, count = call("POST", "/%s/_count" % INDEX, {"query": WITHOUT_SOURCE})
    print("vagas sem %s agora: %d" % (FIELD, count.get("count", 0)))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
