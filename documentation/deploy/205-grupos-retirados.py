# Apaga de vis_instant_message_group os 2 grupos de vagas que deixaram de existir (pedido do usuario em 2026-12-21):
# "Vagas RH / Melhorias JobsNow" (-1001301874026) e "JN Vagas sem escolaridade ou diploma" (-1001125512571).
# Procura pelo chatId, apaga pelo _id e confere. Idempotente: sem os registros, nao faz nada.
# Sem --gravar so mostra o que apagaria. Nenhum segredo e impresso.
# Uso: python -I 205-grupos-retirados.py [destino] [--gravar]   (destino padrao: http://127.0.0.1:9210, o tunel)
import json, os, sys, urllib.error, urllib.request

REMOVED_CHATS = {-1001301874026, -1001125512571}
INDEX = "vis_instant_message_group"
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


def removed_groups():
    status, answer = call("GET", "/" + INDEX + "/_search?size=1000")
    if status != 200:
        raise SystemExit("falha ao ler " + INDEX + ": " + str(status))
    hits = answer["hits"]["hits"]
    return [hit for hit in hits if int(hit["_source"]["chatId"]) in REMOVED_CHATS]


groups = removed_groups()
for group in groups:
    print(("apagando" if write else "a apagar") + ":", group["_id"], group["_source"]["chatId"], group["_source"]["title"])
if not groups:
    print("nenhum dos 2 grupos existe em", INDEX)
    sys.exit(0)
if not write:
    print("rode com --gravar para apagar")
    sys.exit(0)
for group in groups:
    status, _ = call("DELETE", "/" + INDEX + "/_doc/" + group["_id"] + "?refresh=true")
    print("DELETE", group["_id"], status)
left = removed_groups()
print("restaram dos 2 grupos:", len(left))
sys.exit(1 if left else 0)
