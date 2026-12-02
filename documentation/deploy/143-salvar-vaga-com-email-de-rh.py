# Comando /salvarVaga do bot de suporte com um texto que e so um e-mail (2026-12-02): em vez de uma vaga, o comando
# empresta o fluxo do /salvarRh com esse e-mail e, depois da resposta dele, volta a receber vagas. Recrutador novo e
# cadastrado na hora; ativo ou inativo passa pelas copias dos passos de confirmacao do /salvarRh (mesmos motores), cujo
# fim de conversa volta ao passo do texto com a pergunta da proxima vaga.
#
# O que faz: regrava, com o mesmo id do local (regra "igual"), os 11 registros que mudaram nas sementes de
# VisEntityJobPosting (143-sementes-salvar-vaga-com-email-de-rh.jsonl): 3 passos em jn_bot_command_step
# (saveJobPostingText com os desvios askReactivation/askInactivation, e os novos saveJobPostingConfirmRecruiterReactivation
# e saveJobPostingConfirmRecruiterInactivation), as 6 mensagens de fim dos 2 passos novos em
# jn_bot_command_step_end_message e os 2 textos de VisSupportSaveJobPostingMessages.askTheNextText em jn_system_message.
#
# Ordem: DEPOIS do deploy dos consumidores (os passos novos citam as classes novas do vis: com o jar antigo,
# saveJobPostingText nao sabe reconhecer o e-mail, mas nada quebra). O cache das entidades do bot dura 1 h: reiniciar os
# consumidores do PM2 ou esperar a hora passar. Idempotente.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 143-salvar-vaga-com-email-de-rh.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\143-salvar-vaga-com-email-de-rh.py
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
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SEEDS_FILE = os.path.join(here, "143-sementes-salvar-vaga-com-email-de-rh.jsonl")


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

with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
for seed in seeds:
    index = seed["index"]
    path = "/%s/_doc/%s" % (index, urllib.parse.quote(seed["id"], safe=""))
    source = seed["source"]
    call("PUT", path + "?refresh=true", source)
    status, written = call("GET", path)
    ok = status == 200 and written.get("_source") == source
    failures += 0 if ok else 1
    print("%-22s %s %s" % (index, seed["id"], "ok" if ok else "FALHOU"))
print("registros: %d" % len(seeds))
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
