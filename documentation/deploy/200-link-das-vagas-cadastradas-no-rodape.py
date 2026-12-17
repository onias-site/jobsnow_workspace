# Paragrafo aos recrutadores das vagas sem curriculos (2026-12-17, pedido do usuario): nas vagas publicadas pelo user bot
# nos grupos do Telegram e nos filhos do vis_virtual_job_posting_ddd_hour (texto pronto para o WhatsApp), quando o motor
# nao encontra curriculos, VisJobPostingPublishingTexts.recruiters em jn_system_message deixa de terminar em
# "...aderentes a sua vaga." e passa a levar o recrutador a tela das vagas cadastradas:
#   Recrutador, cadastre vagas e receba curriculos exatamente aderentes a sua vaga, <a href="https://onias.site/curriculos/vagas-cadastradas">clicando aqui</a>
# (e o equivalente em ingles). A vaga que encontrou curriculos (recruitersWithTheResumes) nao muda.
#
# Regra "igual": grava os 2 registros (portugues e ingles) com o mesmo _id do codigo. Idempotente. Confere o que gravou.
# Nao depende de deploy: vale para a proxima publicacao depois do cache das entidades (1 h; reiniciar os consumidores e
# publicar nova revisao da API vis resolve antes).
# Uso: & .\com-tunel-de-producao.ps1 -Script .\200-link-das-vagas-cadastradas-no-rodape.py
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
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

NAME = "com.vis.business.job.posting.VisJobPostingPublishingTexts.recruiters"
LINK = "<a href=\"https://onias.site/curriculos/vagas-cadastradas\">"
RECORDS = [
    ("12290a6636e5979659249911defd49a805fe3017", "portuguese",
     "<b>Recrutador, cadastre vagas e receba curr\u00edculos exatamente aderentes \u00e0 sua vaga, " + LINK
     + "clicando aqui</a></b>"),
    ("-2d9444e3f6f4b23f022b6ec80cbd4238211e4640", "english",
     "<b>Recruiter, register job postings and receive resumes that fit exactly your job posting, " + LINK
     + "clicking here</a></b>"),
]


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
for record_id, language, message in RECORDS:
    path = "/jn_system_message/_doc/" + urllib.parse.quote(record_id, safe="")
    before_status, before = call("GET", path)
    found = before_status == 200 and before.get("_source", {}).get("systemMessageName") == NAME
    if not found:
        print("recruiters", language, ": FALHA, registro", record_id, "nao encontrado com o nome", NAME)
        failures += 1
        continue
    source = dict(before["_source"])
    source["message"] = [message]
    status, answer = call("PUT", path + "?refresh=true", source)
    reread_status, reread = call("GET", path)
    ok = status in (200, 201) and reread_status == 200 and reread.get("_source") == source
    print("recruiters", language, ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
