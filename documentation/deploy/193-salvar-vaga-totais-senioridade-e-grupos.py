# /salvarVaga, totais, senioridade e grupos (2026-12-15), parte do Elasticsearch, chamada pelo .ps1 do script 193:
#   1. mapeamento: acrescenta o campo exitBusiness (keyword) ao jn_bot_command e o seniority (keyword) ao vis_job_posting,
#      como nos arquivos de criacao do local, e confere que o mapeamento de cada um ficou igual ao do arquivo;
#   2. sementes (regra "igual"): grava as de 193-sementes-salvar-vaga.jsonl (geradas do codigo pelo .ps1) que diferem do
#      destino: o comando saveJobPosting com o exitBusiness (VisSupportSaveJobPostingTotals, os totais no /sair) e os 2
#      textos novos (VisSupportSaveJobPostingMessages.totals) do jn_system_message.
# Com --contagens so imprime "indice=contagem" de vis_job_posting e vis_job_posting_email_recipient (para a carga dos totais).
# Sem --gravar so mostra o que mudaria. Idempotente.
# Uso: python -I 193-salvar-vaga-totais-senioridade-e-grupos.py [destino] [--gravar] [--contagens]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
write = "--gravar" in sys.argv[1:]
counts_only = "--contagens" in sys.argv[1:]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEEDS_FILE = os.path.join(here, "193-sementes-salvar-vaga.jsonl")
CREATE = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "%s", "database", "elasticsearch",
                      "scripts", "entities", "create", "%s")
NEW_FIELDS = [("jn", "jn_bot_command", "exitBusiness"), ("vis", "vis_job_posting", "seniority")]
COUNTED = ["vis_job_posting", "vis_job_posting_email_recipient"]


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


if counts_only:
    for index in COUNTED:
        call("POST", "/%s/_refresh" % index)
        status, answer = call("GET", "/%s/_count" % index)
        print("%s=%d" % (index, answer.get("count", 0) if status == 200 else 0))
    sys.exit(0)


def label(source):
    for field in ("stepName", "name", "commandName"):
        if source.get(field):
            return "%s=%s" % (field, source[field])
    return ""


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
failures = 0

for cost_center, index, field in NEW_FIELDS:
    with open(CREATE % (cost_center, index), encoding="utf-8") as source:
        expected = json.load(source)["mappings"]["properties"]
    status, mapping = call("GET", "/%s/_mapping" % index)
    properties = mapping[index]["mappings"].get("properties", {})
    if field not in properties:
        if write:
            status, answer = call("PUT", "/%s/_mapping" % index, {"properties": {field: expected[field]}})
            print("mapeamento: %s.%s acrescentado (%s)" % (index, field, status))
            status, mapping = call("GET", "/%s/_mapping" % index)
            properties = mapping[index]["mappings"].get("properties", {})
        else:
            print("mapeamento: %s.%s a acrescentar" % (index, field))
            continue
    same = properties == expected
    failures += 0 if same else 1
    print("mapeamento: %s igual ao do local: %s" % (index, same))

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
        print("  %-32s %-9s %s %s" % (seed["index"], why, seed["id"], label(seed["source"])))
        continue
    call("PUT", path + "?refresh=true", seed["source"])
    status, written = call("GET", path)
    ok = status == 200 and written.get("_source") == seed["source"]
    failures += 0 if ok else 1
    print("  %-32s %-9s %s %s %s" % (seed["index"], why, seed["id"], label(seed["source"]), "ok" if ok else "FALHOU"))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
