# Vagas postadas pelos usuarios e denuncia de vaga falsa (2026-12-10), chamado pelo 185-denuncia-de-vaga-falsa.ps1:
#   1. cria vis_job_posting_locked e vis_job_posting_report com o mapeamento dos arquivos de criacao do local;
#   2. acrescenta posterEmail ao mapeamento de vis_job_posting (campo novo, keyword);
#   3. grava as sementes de 185-sementes-denuncia-de-vaga.jsonl que diferem do destino, com o mesmo id do codigo.
# Sem --gravar so mostra o que mudaria (os passos 1 e 2 tambem). Confere cada coisa gravada. Idempotente. Imprime so
# indice, id e o nome do passo ou da mensagem.
# Uso: python -I 185-denuncia-de-vaga-falsa.py [destino] [--gravar]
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
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEEDS_FILE = os.path.join(here, "185-sementes-denuncia-de-vaga.jsonl")
NEW_INDEXES = ["vis_job_posting_locked", "vis_job_posting_report"]
CHANGED_INDEX = "vis_job_posting"
NEW_FIELD = "posterEmail"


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


def definition_of(index):
    with open(os.path.join(create_dir, index), encoding="utf-8") as definition_file:
        return json.load(definition_file)


def label(source):
    for field in ("stepName", "name", "commandName"):
        if source.get(field):
            return "%s=%s" % (field, source[field])
    return ""


failures = 0
status, cluster = call("GET", "/")
print("destino:", target_url, cluster.get("cluster_name"))

# 1. os indices novos
for index in NEW_INDEXES:
    definition = definition_of(index)
    status, _ = call("HEAD", "/" + index)
    if status == 404 and not write:
        print("%s: a criar" % index)
        continue
    if status == 404:
        status, answer = call("PUT", "/" + index, definition)
        print("criado %s: %s %s" % (index, status, "" if status == 200 else answer))
    status, mapping = call("GET", "/%s/_mapping" % index)
    mappings = mapping.get(index, {}).get("mappings", {})
    same = mappings.get("properties") == definition["mappings"]["properties"] and mappings.get("dynamic") == "strict"
    failures += 0 if same else 1
    print("%s mapeamento igual ao local: %s" % (index, same))

# 2. o campo novo de vis_job_posting
field_definition = definition_of(CHANGED_INDEX)["mappings"]["properties"][NEW_FIELD]
status, mapping = call("GET", "/%s/_mapping" % CHANGED_INDEX)
properties = mapping.get(CHANGED_INDEX, {}).get("mappings", {}).get("properties", {})
if properties.get(NEW_FIELD) != field_definition and not write:
    print("%s.%s: a acrescentar" % (CHANGED_INDEX, NEW_FIELD))
if properties.get(NEW_FIELD) != field_definition and write:
    status, answer = call("PUT", "/%s/_mapping" % CHANGED_INDEX, {"properties": {NEW_FIELD: field_definition}})
    print("%s.%s acrescentado: %s %s" % (CHANGED_INDEX, NEW_FIELD, status, "" if status == 200 else answer))
    status, mapping = call("GET", "/%s/_mapping" % CHANGED_INDEX)
    properties = mapping.get(CHANGED_INDEX, {}).get("mappings", {}).get("properties", {})
if write or properties.get(NEW_FIELD) == field_definition:
    same = properties.get(NEW_FIELD) == field_definition
    failures += 0 if same else 1
    print("%s.%s igual ao local: %s" % (CHANGED_INDEX, NEW_FIELD, same))

# 3. as sementes
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
different = []
for seed in seeds:
    path = "/%s/_doc/%s" % (seed["index"], urllib.parse.quote(seed["id"], safe=""))
    status, current = call("GET", path)
    if status == 200 and current.get("_source") == seed["source"]:
        continue
    different.append((seed, path, "novo" if status == 404 else "diferente"))
print("sementes: %d | a gravar: %d" % (len(seeds), len(different)))
for seed, path, why in different:
    if not write:
        print("  %-36s %-9s %s %s" % (seed["index"], why, seed["id"], label(seed["source"])))
        continue
    call("PUT", path + "?refresh=true", seed["source"])
    status, written = call("GET", path)
    ok = status == 200 and written.get("_source") == seed["source"]
    failures += 0 if ok else 1
    print("  %-36s %-9s %s %s %s" % (seed["index"], why, seed["id"], label(seed["source"]), "ok" if ok else "FALHOU"))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
