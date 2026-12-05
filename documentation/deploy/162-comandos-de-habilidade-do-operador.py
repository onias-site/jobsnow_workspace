# Comandos do bot support em que o operador fornece os dados, sem depender de acao do usuario (2026-12-04): versoes de
# /avaliarSugestaoDeHabilidade e /ajustarHierarquiaDeHabilidades, que rodam os mesmos motores, sem pendencia, sem
# e-mail e sem o limite diario dos usuarios:
#   - /salvarHabilidade <habilidade> (canonico saveSkill): pede os sinonimos e roda VisBusinessSkillSuggestionApply
#     (cria a habilidade em vis_skill ou acrescenta sinonimos); semeado por VisEntitySkillPending;
#   - /alterarHierarquiaDeHabilidades <add|remove> <conhecimento implicito> (canonico changeSkillHierarchy): pede as
#     habilidades e roda VisBusinessSkillFixHierarchyItem em cada uma; semeado por VisEntitySkillFixHierarchyPending.
# Este script leva a producao, com o mesmo id do local (origem), sobrescrevendo o documento inteiro: os 2 comandos
# (jn_bot_command), os 4 passos com as mensagens de fim, os nomes em portugues, as explicacoes e os textos de
# VisSupportSaveSkillMessages e VisSupportChangeSkillHierarchyMessages (jn_system_message); apaga no destino o que for
# desses comandos/passos/textos e nao existir mais na origem.
# Roda junto com o deploy dos consumidores (os passos rodam classes que so existem no codigo novo: rode e logo em
# seguida faca o deploy). Depois, pm2 restart ou esperar 1 h (cache). Idempotente.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 162-comandos-de-habilidade-do-operador.py [destino] [origem]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 162-comandos-de-habilidade-do-operador.py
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
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

COMMANDS = ["saveSkill", "changeSkillHierarchy"]
STEPS = ["saveSkill", "saveSkillSynonyms", "changeSkillHierarchy", "changeSkillHierarchySkills"]
MESSAGES_PREFIXES = ["com.vis.business.bots.skill.save.VisSupportSaveSkillMessages.",
                     "com.vis.business.bots.skill.parent.VisSupportChangeSkillHierarchyMessages."]

# indice -> consulta que acha os registros dos comandos
QUERIES = {
    "jn_bot_command": {"bool": {"filter": [{"terms": {"commandName": COMMANDS}}, {"term": {"botName": "support"}}]}},
    "jn_bot_command_step": {"terms": {"stepName": STEPS}},
    "jn_bot_command_step_end_message": {"terms": {"stepName": STEPS}},
    "jn_bot_command_name": {"terms": {"commandName": COMMANDS}},
    "jn_bot_command_explanation": {"terms": {"commandName": COMMANDS}},
    "jn_system_message": {"bool": {"should": [{"prefix": {"systemMessageName": prefix}} for prefix in MESSAGES_PREFIXES],
                                   "minimum_should_match": 1}},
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

# registros: grava os da origem e apaga do destino os que sumiram da origem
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
