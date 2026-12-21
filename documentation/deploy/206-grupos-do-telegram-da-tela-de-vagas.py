# Grupos do Telegram da tela /estatisticas/telegram/vagas (pedido do usuario em 2026-12-21): o parametro
# com.vis.business.telegram.VisTelegramSystemParameters.groups de jn_system_parameter (regra igual) passa dos 17 links
# antigos aos 3 grupos de vagas que ainda existem: "Chuva de Vagas T.I + RH / R&S", "Vagas de estagio, JR e Trainee em
# T.I" e "Essa e a danca do desempregado" (a semente de VisTelegramSystemParameters, vis 8000fba).
# Grava o registro com o mesmo _id do local, sobrescrevendo, e confere. Idempotente. Sem codigo novo no caminho da
# leitura: nao depende de deploy. O parametro fica 1 hora no cache (e a tela guarda a resposta no navegador): depois,
# nova revisao da API vis, ou esperar a hora. Sem --gravar so mostra o que mudaria. Nenhum segredo e impresso.
# Uso: python -I 206-grupos-do-telegram-da-tela-de-vagas.py [destino] [--gravar]   (destino padrao: http://127.0.0.1:9210)
import json, os, sys, urllib.error, urllib.request

INDEX = "jn_system_parameter"
RECORD_ID = "157c2e401d2b0989f57963dff1cfed2bf619da03"
RECORD = {
    "systemMessageName": "com.vis.business.telegram.VisTelegramSystemParameters.groups",
    "message": [
        "https://t.me/joinchat/q_PRgF_18n00NjEx",
        "https://t.me/+tstPryq-LxBlZDUx",
        "https://t.me/+fHU2a0vppVFlZTVh",
    ],
}
arguments = [argument for argument in sys.argv[1:] if argument != "--gravar"]
write = "--gravar" in sys.argv
target = arguments[0] if arguments else "http://127.0.0.1:9210"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(target + path, data=data, method=method, headers={"Content-Type": "application/json"})
    auth = os.environ.get("ES_DESTINO_AUTH", "")
    if auth and not target.endswith(":9200"):
        request.add_header("Authorization", auth)
    try:
        with opener.open(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def current():
    status, answer = call("GET", "/" + INDEX + "/_doc/" + RECORD_ID)
    return answer.get("_source") if status == 200 else None


before = current()
print("antes:", len(before["message"]) if before else 0, "links")
if before == RECORD:
    print("ja esta com os 3 grupos")
    sys.exit(0)
if not write:
    print("rode com --gravar para gravar os 3 grupos")
    sys.exit(0)
status, _ = call("PUT", "/" + INDEX + "/_doc/" + RECORD_ID + "?refresh=true", RECORD)
print("PUT", status)
after = current()
print("depois:", after["message"] if after else None)
sys.exit(0 if after == RECORD else 1)
