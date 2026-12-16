# Rodape das vagas do /salvarVaga (2026-12-16, pedido do usuario): o ultimo paragrafo de cada vaga publicada pelo user
# bot nos grupos do Telegram (e copiada ao grupo de WhatsApp das remotas), VisJobPostingPublishingTexts.header em
# jn_system_message, deixa de ser o pedido "[AJUDE AS PESSOAS ENCAMINHANDO ESTA VAGA AO MAXIMO DE GRUPOS E PESSOAS QUE
# VOCE PUDER]" e passa a ser a lista dos outros grupos de vagas:
#   Outras vagas
#   Jr, trainee e estagio: https://t.me/+s9crhLq_tLdhZmU5
#   Todas as areas: https://t.me/+fHU2a0vppVFlZTVh
#   Tecnologia: https://t.me/joinchat/q_PRgF_18n00NjEx
# (e o equivalente em ingles).
#
# Regra "igual": grava os 2 registros (portugues e ingles) com o mesmo _id do codigo. Idempotente. Confere o que gravou.
# Nao depende de deploy: vale para a proxima publicacao depois do cache das entidades (1 h; reiniciar os consumidores
# resolve antes).
# Uso: & .\com-tunel-de-producao.ps1 -Script .\196-rodape-das-vagas-com-os-grupos.py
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

NAME = "com.vis.business.job.posting.VisJobPostingPublishingTexts.header"
INTERNS_AND_JUNIORS = "https://t.me/+s9crhLq_tLdhZmU5"
EVERY_AREA = "https://t.me/+fHU2a0vppVFlZTVh"
TECHNOLOGY = "https://t.me/joinchat/q_PRgF_18n00NjEx"
RECORDS = [
    ("6aef1253c5ba760d88652c2b97f730d43fb13e9d", "portuguese",
     "Outras vagas\nJr, trainee e estágio: " + INTERNS_AND_JUNIORS + "\nTodas as áreas: " + EVERY_AREA
     + "\nTecnologia: " + TECHNOLOGY),
    ("69dfe2e45658a49c637b75a90213fea8f4c00548", "english",
     "Other job postings\nJr, trainee and internship: " + INTERNS_AND_JUNIORS + "\nAll areas: " + EVERY_AREA
     + "\nTechnology: " + TECHNOLOGY),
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
        print("header", language, ": FALHA, registro", record_id, "nao encontrado com o nome", NAME)
        failures += 1
        continue
    source = dict(before["_source"])
    source["message"] = [message]
    status, answer = call("PUT", path + "?refresh=true", source)
    reread_status, reread = call("GET", path)
    ok = status in (200, 201) and reread_status == 200 and reread.get("_source") == source
    print("header", language, ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
