# Regioes das vagas (2026-12-17): o campo ddd do vis_job_posting (lista como a do vis_resume, 10 = home office, vazia por
# padrao) e os grupos do jn_grouper por ddd e hora (vis_virtual_job_posting_ddd_hour), lidos por 24 horas pelo endpoint
# GET /resume/{email}/job-postings/ddd/{ddd}. Na ordem:
#   1. mapeamento: acrescenta ddd (integer), como no arquivo de criacao do local, e confere que ficou igual ao arquivo;
#   2. carga: as vagas sem o campo (as gravadas antes) recebem a lista vazia, por update_by_query.
# Rodar ANTES do deploy dos consumidores, do cron e da API vis e DE NOVO logo depois (as vagas que o codigo antigo gravou no
# meio tambem recebem a lista vazia). As vagas home office ja gravadas recebem [10] e entram nos grupos pelo
# 199-vagas-home-office.ps1, depois do deploy. Sem --gravar so mostra o que mudaria. Idempotente.
# Uso: python -I 199-ddd-das-vagas.py [destino] [--gravar]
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
FIELD = "ddd"
# a lista vazia nao e indexada: so o _source distingue "sem o campo" de "lista vazia", por isso o script decide
WITHOUT_DDD = {"bool": {"must_not": [{"exists": {"field": FIELD}}]}}
PUT_EMPTY = "if (ctx._source.containsKey('%s')) { ctx.op = 'noop' } else { ctx._source.%s = [] }" % (FIELD, FIELD)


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
if write:
    body = {"query": WITHOUT_DDD, "script": {"lang": "painless", "source": PUT_EMPTY}}
    status, answer = call("POST", "/%s/_update_by_query?refresh=true&conflicts=proceed" % INDEX, body)
    print("carga: %s vagas com a lista vazia, %s ja tinham o campo (%s), falhas %d" % (
        answer.get("updated"), answer.get("noops"), status, len(answer.get("failures", []))))
    failures += 0 if status == 200 and not answer.get("failures") else 1
else:
    status, count = call("POST", "/%s/_count" % INDEX, {"query": WITHOUT_DDD})
    print("vagas sem ddd ou com a lista vazia: %d" % count.get("count", 0))
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
