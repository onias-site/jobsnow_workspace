# Grava no destino os textos de VisJobPostingPublishingTexts (jn_system_message) de 208-sementes-cabecalho-curto-das-vagas.jsonl
# (geradas do codigo pelo .ps1 do script 208) que diferem do que esta la, com o mesmo id do codigo (regra "igual"): o
# cabecalho curto das vagas (opening e whatsAppOpening, pedido do usuario em 2026-12-21). As outras sementes de
# VisEntityJobPosting do arquivo ficam de fora. Sem --gravar so lista o que mudaria. Confere cada registro gravado.
# Idempotente.
# Uso: python -I 208-cabecalho-curto-das-vagas.py [destino] [--gravar]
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
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEEDS_FILE = os.path.join(here, "208-sementes-cabecalho-curto-das-vagas.jsonl")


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


def label(source):
    for field in ("systemMessageName", "stepName", "name", "commandName"):
        if source.get(field):
            return "%s=%s %s" % (field, source[field], source.get("language", ""))
    return ""


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
PREFIX = "com.vis.business.job.posting.VisJobPostingPublishingTexts."
seeds = [seed for seed in seeds if seed["index"] == "jn_system_message"
         and seed["source"].get("systemMessageName", "").startswith(PREFIX)]
different, failures = [], 0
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
