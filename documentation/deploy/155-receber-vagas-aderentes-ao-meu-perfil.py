# /receberMensagens <email> vira /receberVagasAderentesAoMeuPerfil (2026-12-03), no bot user (comando canonico
# receiveMessages, vis; a fila JbBusinessRunBotCommand~user~receiveMessages nao muda):
#   1. o bot pede o e-mail (o e-mail deixou de ser parametro do comando);
#   2. o e-mail passa por um FSED: sem senha em js_login_password (401) "Primeiro cadastre o seu usuario...", curriculo
#      em vis_inactive_resume (301) "Reative o seu curriculo...", sem curriculo em vis_resume (404) "Cadastre o seu
#      curriculo..."; no sucesso o bot avisa, manda ver as vagas em https://onias.site/meus-dados/vagas?tab=posts e pede
#      o token de login;
#   3. o token certo grava o chat em jn_instant_messenger_user (como antes).
# js_login_password e do js: o vis a obtem pelo nome da classe que o js semeia na entidade nova jn_foreign_entity
# (JnEntityForeignEntity, regra "igual").
# Este script leva a producao, com o mesmo id do local (origem), sobrescrevendo o documento inteiro:
#   1. o indice novo jn_foreign_entity, com o mapeamento do arquivo de criacao do local, e a sua semente;
#   2. o comando receiveMessages (jn_bot_command, sem o parametro email), os 3 passos (receiveMessages,
#      receiveMessagesEmail e receiveMessagesToken) com as mensagens de fim, o nome em portugues, as explicacoes e os
#      textos de VisUserReceiveMessagesMessages (jn_system_message);
#   3. apaga no destino o que for desses comandos/passos/textos e nao existir mais na origem.
# Roda ANTES do deploy dos consumidores (o passo novo roda a classe VisUserReceiveMessagesCheckEmail, que so existe no
# codigo novo; com o codigo velho no ar, o passo receiveMessages apontaria para VisUserReceiveMessagesAskEmail, que nao
# existe nele: por isso o ideal e rodar e logo em seguida fazer o deploy). Depois, pm2 restart ou esperar 1 h (cache).
# Idempotente.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 155-receber-vagas-aderentes-ao-meu-perfil.py [destino] [origem]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 155-receber-vagas-aderentes-ao-meu-perfil.py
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
here = os.path.dirname(os.path.abspath(__file__))
create_dir = os.path.join(here, "..", "..", "ccp_rest-api-tests_jobsnow", "documentation", "jn", "database",
                          "elasticsearch", "scripts", "entities", "create")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

NEW_INDEX = "jn_foreign_entity"
COMMAND = "receiveMessages"
STEPS = ["receiveMessages", "receiveMessagesEmail", "receiveMessagesToken"]
MESSAGES_PREFIX = "com.vis.business.bots.receive.messages.VisUserReceiveMessagesMessages."

# indice -> consulta que acha os registros do comando
QUERIES = {
    NEW_INDEX: {"match_all": {}},
    "jn_bot_command": {"bool": {"filter": [{"term": {"commandName": COMMAND}}, {"term": {"botName": "user"}}]}},
    "jn_bot_command_step": {"terms": {"stepName": STEPS}},
    "jn_bot_command_step_end_message": {"terms": {"stepName": STEPS}},
    "jn_bot_command_name": {"term": {"commandName": COMMAND}},
    "jn_bot_command_explanation": {"term": {"commandName": COMMAND}},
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


def target(method, path, body=None):
    return call(target_url, method, path, body, auth)


def search(base, authorization, index, query):
    status, answer = call(base, "POST", "/%s/_search" % index, {"size": 500, "query": query}, authorization)
    if status == 404:
        return {}
    hits = answer.get("hits", {}).get("hits", [])
    return {hit["_id"]: hit["_source"] for hit in hits}


status, cluster = target("GET", "/")
print("destino:", cluster.get("cluster_name"), "| origem:", source_url)
failures = 0

# 1. indice novo
with open(os.path.join(create_dir, NEW_INDEX), encoding="utf-8") as definition_file:
    definition = json.load(definition_file)
status, _ = target("HEAD", "/" + NEW_INDEX)
if status == 404:
    status, answer = target("PUT", "/" + NEW_INDEX, definition)
    print("criado %s: %s" % (NEW_INDEX, status))
status, mapping = target("GET", "/%s/_mapping" % NEW_INDEX)
mappings = mapping[NEW_INDEX]["mappings"]
same = mappings.get("properties") == definition["mappings"]["properties"] and mappings.get("dynamic") == "strict"
failures += 0 if same else 1
print("%-34s mapeamento igual ao local: %s" % (NEW_INDEX, same))

# 2 e 3. registros: grava os da origem e apaga do destino os que sumiram da origem
for index, query in QUERIES.items():
    source_records = search(source_url, "", index, query)
    if not source_records:
        print("%-34s NENHUM registro na origem: confira o ES local" % index)
        failures += 1
        continue
    target_records = search(target_url, auth, index, query)
    for record_id, source in source_records.items():
        path = "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))
        target("PUT", path + "?refresh=true", source)
        status, written = target("GET", path)
        ok = status == 200 and written.get("_source") == source
        failures += 0 if ok else 1
        print("%-34s %-42s %s" % (index, record_id[:42], "ok" if ok else "FALHOU"))
    for record_id in target_records:
        if record_id in source_records:
            continue
        path = "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))
        status, _ = target("DELETE", path + "?refresh=true")
        print("%-34s %-42s apagado (%s)" % (index, record_id[:42], status))
sys.exit(1 if failures else 0)
