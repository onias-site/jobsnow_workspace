# Fim do relatorio diario das vagas do /salvarVaga (2026-12-10, a pedido do usuario): o e-mail das 20:00
# (VisBusinessReportTheJobPostingTotals, job jobsnow-relatorio-das-vagas) saiu do codigo. Este script apaga de producao os
# registros que o script 150 gravou, pelos mesmos _id (150-sementes-relatorio-das-vagas.jsonl):
#   - os 2 templates do e-mail (jn_email_template_message, VisMessages$VisReportTheJobPostingTotals, portugues e ingles);
#   - os parametros de envio (jn_email_parameters_to_send);
#   - o parametro de sistema VisJobPostingReportSystemParameters.recipients (jn_system_parameter).
# O job do Cloud Run e o seu agendamento no Cloud Scheduler saem pela lista de aposentados do script 32 (ou a mao:
# gcloud scheduler jobs delete / gcloud run jobs delete jobsnow-relatorio-das-vagas). Os contadores de vis_job_posting no
# jn_grouper (vagas, rh e e-mails por dia e por mes) ficam: sao escritos pelo fluxo da vaga, nao pelo relatorio.
# Idempotente: um registro que ja nao existe e reportado e ignorado. Confere que nada sobrou.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -I 184-apagar-relatorio-diario-das-vagas.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\184-apagar-relatorio-diario-das-vagas.py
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


def call(method, path):
    request = urllib.request.Request(target_url + path, method=method)
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
failures = 0
for seed in seeds:
    index, record_id, source = seed["index"], seed["id"], seed["source"]
    name = source.get("templateId") or source.get("systemMessageName")
    label = "%s %s %s" % (index, name.rsplit(".", 1)[-1], source.get("language", ""))
    path = "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))
    status, answer = call("DELETE", path + "?refresh=true")
    deleted = status == 200
    status, answer = call("GET", path)
    gone = status == 404
    print(label, ":", "apagado" if deleted else "ja nao existia", "e conferido" if gone else "- AINDA EXISTE")
    failures += 0 if gone else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
