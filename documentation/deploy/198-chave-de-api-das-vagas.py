# Entidade nova vis_job_posting_api_key (VisEntityJobPostingApiKey, 2026-12-16): as chaves de API do endpoint
# POST /resume/{email}/job-postings da API vis, que um robo usa no cabecalho apiKey no lugar da sessao de um login; so o
# SHA-256 da chave fica gravado, com o SHA-1 do e-mail a que ela vale e o milissegundo em que vence (1 ano).
# Este script cria o indice no destino com o mapeamento do arquivo de criacao do local, confere o mapeamento e, com
# --gravar, grava os registros do jsonl gerado pelo IssueJobPostingApiKey.java (o .ps1 do script 198), conferindo cada um.
# Roda ANTES do deploy da API vis. Idempotente (indice existente nao e recriado).
# Uso: python -I 198-chave-de-api-das-vagas.py [destino] [--gravar]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
write = "--gravar" in sys.argv[1:]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
create_dir = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "vis", "database",
                          "elasticsearch", "scripts", "entities", "create")
RECORDS_FILE = os.path.join(here, "198-registro-da-chave.jsonl")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

NEW_INDEX = "vis_job_posting_api_key"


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
if status == 404 and not write:
    print("%s nao existe: sera criado com --gravar" % NEW_INDEX)
    print("simulacao: nada gravado (passe --gravar)")
    sys.exit(0)
if status == 404:
    status, answer = target("PUT", "/" + NEW_INDEX, definition)
    print("criado %s: %s %s" % (NEW_INDEX, status, "" if status == 200 else answer))
status, mapping = target("GET", "/%s/_mapping" % NEW_INDEX)
mappings = mapping.get(NEW_INDEX, {}).get("mappings", {})
same = mappings.get("properties") == definition["mappings"]["properties"] and mappings.get("dynamic") == "strict"
print("%s mapeamento igual ao local: %s" % (NEW_INDEX, same))
if not same:
    sys.exit(1)
if not write or not os.path.exists(RECORDS_FILE):
    print("nenhuma chave a gravar" if write else "simulacao: nada gravado (passe --gravar)")
    sys.exit(0)
failures = 0
with open(RECORDS_FILE, encoding="utf-8") as records_file:
    records = [json.loads(line) for line in records_file if line.strip()]
for record in records:
    path = "/%s/_doc/%s" % (record["index"], urllib.parse.quote(record["id"], safe=""))
    target("PUT", path + "?refresh=true", record["source"])
    status, written = target("GET", path)
    ok = status == 200 and written.get("_source") == record["source"]
    failures += 0 if ok else 1
    print("  chave gravada (id %s...): %s" % (record["id"][:8], "ok" if ok else "FALHOU"))
os.remove(RECORDS_FILE)
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
