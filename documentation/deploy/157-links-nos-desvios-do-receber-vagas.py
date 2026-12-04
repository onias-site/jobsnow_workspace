# Os desvios do /receberVagasAderentesAoMeuPerfil (comando receiveMessages do bot user, vis) passam a dizer ao usuario
# para onde ir (2026-12-04):
#   - sem senha em js_login_password (401): https://onias.site?modal=login (o front abre o modal de login desde a
#     revisao jobsnow-front-00059-q9b);
#   - curriculo em vis_inactive_resume (301) ou sem curriculo em vis_resume (404, tambem no passo do token):
#     https://onias.site/meus-dados/sobre-mim
# Os textos dos desvios do passo do e-mail ficam no fluxo do passo (jn_bot_command_step, receiveMessagesEmail); o do
# curriculo nao encontrado no passo do token fica em jn_system_message (VisUserReceiveMessagesMessages.resumeNotFound).
# Este script copia da origem (ES local, com as sementes do codigo novo) para o destino, com o mesmo id, sobrescrevendo
# o documento inteiro, os 3 passos do comando e os textos de VisUserReceiveMessagesMessages, e confere que os links
# chegaram. Nao muda codigo nem mapeamento: o cache das entidades dura 1 h (pm2 restart dos consumidores para valer ja).
# Idempotente.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 157-links-nos-desvios-do-receber-vagas.py [destino] [origem]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 157-links-nos-desvios-do-receber-vagas.py
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
source_url = arguments[1].rstrip("/") if len(arguments) > 1 else "http://127.0.0.1:9200"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

STEPS = ["receiveMessages", "receiveMessagesEmail", "receiveMessagesToken"]
MESSAGES_PREFIX = "com.vis.business.bots.receive.messages.VisUserReceiveMessagesMessages."
LINKS = ["https://onias.site?modal=login", "https://onias.site/meus-dados/sobre-mim"]

QUERIES = {
    "jn_bot_command_step": {"terms": {"stepName": STEPS}},
    "jn_system_message": {"prefix": {"systemMessageName": MESSAGES_PREFIX}},
}


def call(base_url, method, path, body=None, authorization=""):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(base_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if authorization:
        request.add_header("Authorization", authorization)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def search(base, authorization, index, query):
    status, answer = call(base, "POST", "/%s/_search" % index, {"size": 500, "query": query}, authorization)
    hits = answer.get("hits", {}).get("hits", [])
    return {hit["_id"]: hit["_source"] for hit in hits}


status, cluster = call(target_url, "GET", "/", None, auth)
print("destino:", cluster.get("cluster_name"), "| origem:", source_url)
failures = 0
written_text = ""
for index, query in QUERIES.items():
    source_records = search(source_url, "", index, query)
    if not source_records:
        print("%-22s NENHUM registro na origem: confira o ES local" % index)
        failures += 1
        continue
    for record_id, source in source_records.items():
        path = "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))
        call(target_url, "PUT", path + "?refresh=true", source, auth)
        status, written = call(target_url, "GET", path, None, auth)
        ok = status == 200 and written.get("_source") == source
        failures += 0 if ok else 1
        written_text += json.dumps(written.get("_source", {}), ensure_ascii=False)
        print("%-22s %-42s %s" % (index, record_id[:42], "ok" if ok else "FALHOU"))

for link in LINKS:
    present = link in written_text
    failures += 0 if present else 1
    print("link %-42s %s" % (link, "presente" if present else "AUSENTE (a origem tem as sementes novas?)"))
sys.exit(1 if failures else 0)
