# Vagas de todas as areas no /salvarVaga (2026-12-16), parte do Elasticsearch, chamada pelo .ps1 do script 194:
# acrescenta o campo technology (boolean) ao vis_job_posting, como no arquivo de criacao do local, e confere que o
# mapeamento ficou igual ao do arquivo. Sem --gravar so mostra o que mudaria. Idempotente.
# Uso: python -I 194-vagas-de-todas-as-areas.py [destino] [--gravar]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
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
CREATE = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "%s", "database", "elasticsearch",
                      "scripts", "entities", "create", "%s")
NEW_FIELDS = [("vis", "vis_job_posting", "technology")]


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
failures = 0
for cost_center, index, field in NEW_FIELDS:
    with open(CREATE % (cost_center, index), encoding="utf-8") as source:
        expected = json.load(source)["mappings"]["properties"]
    status, mapping = call("GET", "/%s/_mapping" % index)
    properties = mapping[index]["mappings"].get("properties", {})
    if field not in properties:
        if not write:
            print("mapeamento: %s.%s a acrescentar" % (index, field))
            continue
        status, answer = call("PUT", "/%s/_mapping" % index, {"properties": {field: expected[field]}})
        print("mapeamento: %s.%s acrescentado (%s)" % (index, field, status))
        status, mapping = call("GET", "/%s/_mapping" % index)
        properties = mapping[index]["mappings"].get("properties", {})
    same = properties == expected
    failures += 0 if same else 1
    print("mapeamento: %s igual ao do local: %s" % (index, same))
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
