# Entidade nova vis_allow_linkedin_viewing (VisEntityAllowLinkedinViewing, 2026-12-10): os enderecos de LinkedIn cuja
# visualizacao e permitida, um registro por endereco, guardado puro (sem hash); o unico campo, linkedinAddress, e a
# chave primaria. Sincrona, sem semente (regra "nao-levar": producao e a fonte da verdade).
# Este script cria o indice no destino com o mapeamento do arquivo de criacao do local e confere o mapeamento.
# Roda ANTES do deploy de qualquer servico que use a entidade. Idempotente (indice existente nao e recriado).
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 181-indice-vis-allow-linkedin-viewing.py [destino]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 181-indice-vis-allow-linkedin-viewing.py
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
create_dir = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "vis", "database",
                          "elasticsearch", "scripts", "entities", "create")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

NEW_INDEX = "vis_allow_linkedin_viewing"


def target(method, path, body=None):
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


status, cluster = target("GET", "/")
print("destino:", target_url, cluster.get("cluster_name"))
with open(os.path.join(create_dir, NEW_INDEX), encoding="utf-8") as definition_file:
    definition = json.load(definition_file)
status, _ = target("HEAD", "/" + NEW_INDEX)
if status == 404:
    status, answer = target("PUT", "/" + NEW_INDEX, definition)
    print("criado %s: %s %s" % (NEW_INDEX, status, "" if status == 200 else answer))
status, mapping = target("GET", "/%s/_mapping" % NEW_INDEX)
mappings = mapping.get(NEW_INDEX, {}).get("mappings", {})
same = mappings.get("properties") == definition["mappings"]["properties"] and mappings.get("dynamic") == "strict"
print("%s mapeamento igual ao local: %s" % (NEW_INDEX, same))
sys.exit(0 if same else 1)
