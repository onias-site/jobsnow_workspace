# Relatorio diario das vagas do /salvarVaga (2026-12-03): todo dia as 20:00 o job jobsnow-relatorio-das-vagas
# (VisBusinessReportTheJobPostingTotals) manda por e-mail os totais do dia e do mes que os contadores de vis_job_posting
# guardam no jn_grouper (vagas salvas, recrutadores adicionados, e-mails de curriculos enviados).
#
# O que faz, com o mesmo _id do codigo (150-sementes-relatorio-das-vagas.jsonl, os registros que
# VisJobPostingReportSeeds.getSeeds, chamado pelo getFirstRecordsToInsert de VisEntityJobPosting, gravou no ES local):
#   1. regra "igual": grava os 2 templates do e-mail (portugues e ingles, VisMessages$VisReportTheJobPostingTotals);
#   2. regra "adaptar": grava os parametros de envio com o sender copiado dos parametros do e-mail diario de curriculos
#      (VisNotifyRecruiterAboutResumes) do proprio destino;
#   3. o parametro de sistema VisJobPostingReportSystemParameters.recipients (quem recebe, um e-mail por linha): so se
#      nao existir no destino, para nao desfazer uma troca feita em producao.
# Idempotente. Confere o que gravou. Roda ANTES do deploy do cron (o job das 20:00 le os templates). Depois: cache das
# entidades de 1 h (o job e um processo novo a cada execucao, nao guarda cache).
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -I 150-relatorio-diario-das-vagas.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\150-relatorio-diario-das-vagas.py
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

SEEDS_FILE = os.path.join(here, "150-sementes-relatorio-das-vagas.jsonl")
DAILY = "com.vis.messages.VisMessages$VisNotifyRecruiterAboutResumes"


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


def get(index, record_id):
    status, answer = call("GET", "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe="")))
    return answer.get("_source") if status == 200 else None


def put(index, record_id, source):
    status, answer = call("PUT", "/%s/_doc/%s?refresh=true" % (index, urllib.parse.quote(record_id, safe="")), source)
    return status in (200, 201), answer


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
failures = 0

status, found = call("POST", "/jn_email_parameters_to_send/_search", {"size": 100, "query": {"match_all": {}}})
daily_parameters = [hit["_source"] for hit in found["hits"]["hits"] if hit["_source"].get("templateId") == DAILY]
if len(daily_parameters) != 1:
    print("parametros do e-mail diario: esperado 1, achados", len(daily_parameters), "- nada gravado")
    sys.exit(1)
daily_parameters = daily_parameters[0]

for seed in seeds:
    index, record_id, source = seed["index"], seed["id"], seed["source"]
    name = source.get("templateId") or source.get("systemMessageName")
    label = "%s %s %s" % (index, name.rsplit(".", 1)[-1], source.get("language", ""))
    if index == "jn_system_parameter":
        # 3. so se nao existir
        current = get(index, record_id)
        if current is not None:
            print(label, ": ja existe no destino (", current.get("message"), "), mantido")
            continue
    if index == "jn_email_parameters_to_send":
        # 2. adaptar: o sender do e-mail diario do destino
        source = dict(source, sender=daily_parameters["sender"])
    ok, answer = put(index, record_id, source)
    reread = get(index, record_id)
    ok = ok and reread == source
    print(label, ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
