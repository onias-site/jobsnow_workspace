"""Junta os e-mails legiveis que a producao deixou fora do Elasticsearch (onde so ha o SHA-1 deles), para o e-mail mensal
das vagas aos candidatos (enviar-vagas-do-mes-aos-candidatos.ps1) achar o endereco dos donos de curriculo:

  1. a atividade do SendGrid (GET /v3/messages, os ultimos 30 dias): o destinatario de cada e-mail enviado (token de
     login, curriculo salvo, convites...), com a chave tokenEmailKey de C:\\segredos\\producao.json;
  2. os logs de requisicao do Cloud Run (run.googleapis.com/requests, 30 dias de retencao): os enderecos que aparecem
     nas URLs (/resume/{email}, /login/{email}, ?email=...), lidos pela API do Cloud Logging com o token do gcloud.

O arquivo de saida acumula: cada execucao acrescenta os enderecos novos aos que ja estavam la, entao o que sai dos 30
dias das fontes continua conhecido. Um endereco por linha, em minusculas. Nenhum endereco e impresso, so as contagens.

Uso: python -I coletar-emails-legiveis.py <arquivo acumulado> [dias, padrao 30]
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PROJECT = "jobsnow-prd"
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
output = sys.argv[1]
days = int(sys.argv[2]) if len(sys.argv) > 2 else 30
now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def call(request, attempts=8):
    for attempt in range(attempts):
        try:
            with opener.open(request, timeout=120) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise
            # o SendGrid da, em X-RateLimit-Reset, os segundos que faltam para liberar (6 chamadas por minuto)
            reset = error.headers.get("X-RateLimit-Reset")
            wait = int(reset) + 1 if reset and reset.isdigit() else 15 * (attempt + 1)
            time.sleep(min(max(wait, 5), 90))
    raise RuntimeError("a fonte nao respondeu depois de varias tentativas")


def add(found, text):
    for match in EMAIL.findall(text or ""):
        found.add(match.strip().lower())


def from_sendgrid(found):
    production = json.load(open(r"C:\segredos\producao.json", encoding="utf-8"))
    key = production["tokenEmailKey"]

    def window(start, end):
        query = 'last_event_time BETWEEN TIMESTAMP "%s" AND TIMESTAMP "%s"' % (iso(start), iso(end))
        url = "https://api.sendgrid.com/v3/messages?limit=1000&query=" + urllib.parse.quote(query)
        request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
        messages = call(request).get("messages", [])
        # 6 chamadas por minuto: espaca para quase nunca levar 429
        time.sleep(10.5)
        # 1000 = o limite da API: a janela e partida ao meio ate caber
        if len(messages) >= 1000 and (end - start) > datetime.timedelta(minutes=10):
            middle = start + (end - start) / 2
            window(start, middle)
            window(middle, end)
            return
        for message in messages:
            add(found, message.get("to_email"))

    start = now - datetime.timedelta(days=days)
    while start < now:
        end = min(start + datetime.timedelta(days=1), now)
        window(start, end)
        start = end


def from_cloud_logging(found):
    gcloud = os.path.join(os.environ["LOCALAPPDATA"], "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
    token = subprocess.run([gcloud, "auth", "print-access-token"], capture_output=True, text=True, check=True).stdout.strip()
    start = now - datetime.timedelta(days=days)
    log_filter = ('logName="projects/%s/logs/run.googleapis.com%%2Frequests" AND timestamp>="%s" '
                  'AND (httpRequest.requestUrl:"@" OR httpRequest.requestUrl:"%%40")') % (PROJECT, iso(start))
    body = {"resourceNames": ["projects/" + PROJECT], "filter": log_filter, "pageSize": 1000}
    while True:
        request = urllib.request.Request("https://logging.googleapis.com/v2/entries:list", data=json.dumps(body).encode(),
                                         method="POST", headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        page = call(request)
        for entry in page.get("entries", []):
            url = entry.get("httpRequest", {}).get("requestUrl", "")
            add(found, urllib.parse.unquote(url))
        token_of_the_next = page.get("nextPageToken")
        if not token_of_the_next:
            return
        body["pageToken"] = token_of_the_next
        time.sleep(1)


known = set()
if os.path.exists(output):
    with open(output, encoding="utf-8") as file:
        known = {line.strip() for line in file if line.strip()}
before = len(known)

sendgrid = set()
from_sendgrid(sendgrid)
logs = set()
from_cloud_logging(logs)
known |= sendgrid | logs

os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
with open(output, "w", encoding="utf-8", newline="\n") as file:
    for email in sorted(known):
        file.write(email + "\n")
print("enderecos: sendgrid=%d logs=%d antes=%d agora=%d" % (len(sendgrid), len(logs), before, len(known)))
