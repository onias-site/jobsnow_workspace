# Exclusao de dados a pedido do dono do e-mail (2026-12-14): cria no destino os indices da entidade nova
# JnEntityDataExclusionRequestPending (jn_data_exclusion_request_pending e a gemea jn_data_exclusion_request_solved) e grava
# as sementes do 192-sementes-exclusao-de-dados.jsonl (gerado por DumpDataExclusionSeeds.java, com o _id do codigo):
#   1. regra "igual": os 2 templates de JnNotifyUserAboutDataExclusionToken (o e-mail do token);
#   2. regra "adaptar": os parametros de envio, com o sender copiado dos parametros do token de login
#      (JnNotifyUserAboutLoginToken) do proprio destino; o moreParameters.frontendUrl vem do codigo (https://onias.site);
#   3. regra "igual": as assinaturas de JsBusinessDeleteTheDataOfTheEmailFromJs e VisBusinessDeleteTheDataOfTheEmailFromVis
#      ao delete de jn_data_exclusion_request_pending em jn_write_event_subscribers, pelo mesmo script atomico do codigo
#      (acrescenta o assinante que falta, nunca tira os outros).
# O mapeamento vem do arquivo de criacao do local (ccp_rest-api-tests_jobsnow/documentation/jn/.../create/<indice>); a gemea
# usa o mesmo. Roda ANTES do deploy da API js e dos consumidores (a API grava no indice, os consumidores leem as assinaturas).
# Idempotente: indice existente so tem o mapeamento conferido; registro existente e regravado igual. Confere o que gravou.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -I 192-exclusao-de-dados.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\192-exclusao-de-dados.py
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

MAIN_INDEX = "jn_data_exclusion_request_pending"
INDICES = [MAIN_INDEX, "jn_data_exclusion_request_solved"]
SEEDS_FILE = os.path.join(here, "192-sementes-exclusao-de-dados.jsonl")
CREATE_FILE = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "jn", "database",
                           "elasticsearch", "scripts", "entities", "create", MAIN_INDEX)
LOGIN_TOKEN = "com.jn.business.messages.JnMessages$JnNotifyUserAboutLoginToken"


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


def doc_path(index, record_id):
    return "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))


def get(index, record_id):
    status, answer = call("GET", doc_path(index, record_id))
    return answer.get("_source") if status == 200 else None


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))

with open(CREATE_FILE, encoding="utf-8") as source:
    definition = json.load(source)
expected = definition["mappings"]["properties"]

failures = 0
for index in INDICES:
    status, _ = call("HEAD", "/" + index)
    if status == 404:
        status, answer = call("PUT", "/" + index, definition)
        print("criado:", index, status, answer.get("acknowledged"))
        if status != 200:
            print(answer)
            sys.exit(1)
    else:
        print("ja existia:", index)
    status, mapping = call("GET", "/" + index + "/_mapping")
    properties = mapping[index]["mappings"].get("properties", {})
    dynamic = mapping[index]["mappings"].get("dynamic")
    same = properties == expected and dynamic == "strict"
    print("  mapeamento igual ao local:", same, "dynamic:", dynamic)
    failures += 0 if same else 1

with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]

status, found = call("POST", "/jn_email_parameters_to_send/_search", {"size": 100, "query": {"match_all": {}}})
login_token = [hit["_source"] for hit in found["hits"]["hits"] if hit["_source"].get("templateId") == LOGIN_TOKEN]
if len(login_token) != 1:
    print("parametros do token de login: esperado 1, achados", len(login_token), "- nenhuma semente gravada")
    sys.exit(1)
sender = login_token[0]["sender"]

for seed in seeds:
    index, record_id, operation, source = seed["index"], seed["id"], seed["operation"], seed["source"]
    if operation == "scriptedUpdate":
        body = {"script": {"source": source["script"], "params": source["params"], "lang": "painless"},
                "upsert": source["upsert"], "scripted_upsert": source["scriptedUpsert"]}
        path = "/%s/_update/%s?refresh=true" % (index, urllib.parse.quote(record_id, safe=""))
        status, answer = call("POST", path, body)
        reread = get(index, record_id) or {}
        wanted = source["params"]["subscribers"]
        ok = status in (200, 201) and all(subscriber in reread.get("subscribers", []) for subscriber in wanted)
        print("%s %s: %s" % (index, wanted[0].rsplit(".", 1)[-1], "gravado e conferido" if ok else "FALHA " + json.dumps(answer)[:300]))
        failures += 0 if ok else 1
        continue
    if index == "jn_email_parameters_to_send":
        source = dict(source, sender=sender)
    status, answer = call("PUT", doc_path(index, record_id) + "?refresh=true", source)
    reread = get(index, record_id)
    ok = status in (200, 201) and reread == source
    print("%s %s: %s" % (index, source.get("language", "parametros"), "gravado e conferido" if ok else "FALHA " + json.dumps(answer)[:300]))
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
