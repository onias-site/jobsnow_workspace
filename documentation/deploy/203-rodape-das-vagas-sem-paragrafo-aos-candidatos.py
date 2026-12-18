# Rodape das vagas dos grupos sem o paragrafo aos candidatos (2026-12-17, pedido do usuario): "E cansativo buscar vagas
# pro teu perfil neste grupo? Fale comigo ... aqui" repetia o cabecalho novo (VisJobPostingPublishingTexts.opening, script
# 201) e saiu do rodape, que fica com o paragrafo aos recrutadores e os links dos outros grupos. O item candidates de
# VisJobPostingPublishingTexts foi apagado do codigo; este script apaga os seus 2 registros de jn_system_message
# (portugues e ingles), para o checar-producao nao apontar um nome de classe sem codigo (passo 3).
# Ordem: DEPOIS de `/ccp-deploy consumidores vis` (o codigo antigo ainda le os 2 textos). Idempotente. Confere o que apagou.
# Uso: & .\com-tunel-de-producao.ps1 -Script .\203-rodape-das-vagas-sem-paragrafo-aos-candidatos.py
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

NAME = "com.vis.business.job.posting.VisJobPostingPublishingTexts.candidates"
RECORDS = [("-10db59809765d123e6d1ac741285513d1688307", "portuguese"),
           ("-68d5b5adc44d7902296d0768417c2c4ca8ef76ea", "english")]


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
for record_id, language in RECORDS:
    path = "/jn_system_message/_doc/" + urllib.parse.quote(record_id, safe="")
    before_status, before = call("GET", path)
    if before_status == 404:
        print("candidates", language, ": ja apagado")
        continue
    if before.get("_source", {}).get("systemMessageName") != NAME:
        print("candidates", language, ": FALHA, o registro", record_id, "nao e de", NAME)
        failures += 1
        continue
    call("DELETE", path + "?refresh=true")
    after_status, _ = call("GET", path)
    ok = after_status == 404
    print("candidates", language, ": apagado e conferido" if ok else ": FALHA, ainda existe")
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
