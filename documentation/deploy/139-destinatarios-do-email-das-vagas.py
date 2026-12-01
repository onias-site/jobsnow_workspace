# Cria no destino o indice vis_job_posting_email_recipient (2026-11-30): a entidade nova VisEntityJobPostingEmailRecipient,
# descartavel por dia, que guarda o destinatario (email, SHA-1) de cada e-mail de curriculos de uma vaga do /salvarVaga
# que foi de fato enviado (VisBusinessSendTheResumesToTheRecruiterOfTheJobPosting, na fila de vis_job_posting).
# O mapeamento vem do arquivo de criacao do local (ccp_rest-api-tests_jobsnow/documentation/vis/.../create/<indice>).
# Sem carga: os registros nascem com os proximos envios.
# Ordem: ANTES do deploy dos consumidores (a fila de vis_job_posting grava no indice).
# Idempotente: indice existente so tem o mapeamento conferido.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 139-destinatarios-do-email-das-vagas.py [destino]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 139-destinatarios-do-email-das-vagas.py
import json
import os
import sys
import urllib.error
import urllib.request

INDEX = "vis_job_posting_email_recipient"
target_url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
create_file = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "vis", "database",
                           "elasticsearch", "scripts", "entities", "create", INDEX)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


with open(create_file, encoding="utf-8") as source:
    definition = json.load(source)
expected = definition["mappings"]["properties"]

status, _ = call("HEAD", "/" + INDEX)
if status == 404:
    status, answer = call("PUT", "/" + INDEX, definition)
    print("criado:", status, answer.get("acknowledged"))
    if status != 200:
        print(answer)
        sys.exit(1)
else:
    print("ja existia:", INDEX)

status, mapping = call("GET", "/" + INDEX + "/_mapping")
properties = mapping[INDEX]["mappings"].get("properties", {})
dynamic = mapping[INDEX]["mappings"].get("dynamic")
same = properties == expected and dynamic == "strict"
print("mapeamento igual ao local:", same, properties, "dynamic:", dynamic)
if not same:
    sys.exit(1)
