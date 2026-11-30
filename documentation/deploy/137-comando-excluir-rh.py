# Comando /deleteRecruiter <email> do bot de suporte (/excluirRh, 2026-11-30): o operador tira o recrutador de
# vis_recruiter e da gemea vis_inactive_recruiter de uma vez (deleteAnyWhere, com o historico do versionavel) e o grava em
# vis_recruiter_unsubscribed; um e-mail que nao era recrutador e descadastrado do mesmo jeito; sem confirmacao.
# Este script leva a producao as sementes de 137-sementes-comando-excluir-rh.jsonl (mesmo id do local, regra "igual"),
# semeadas por VisEntityRecruiterUnsubscribed: o comando, o passo (VisSupportDeleteRecruiter), o nome em portugues, as
# explicacoes, as mensagens de fim e os textos (jn_system_message). As sementes foram extraidas do ES local depois de
# DeleteRecruiterThroughSupportBotTest grava-las pela entidade.
# A fila nova JbBusinessRunBotCommand~support~deleteRecruiter esta em topicos.tsv: rodar o 03-criar-filas.ps1 antes do
# deploy dos consumidores.
# Ordem: 03-criar-filas.ps1, este script e depois o deploy dos consumidores (o bot le os comandos quando inicia; o cache
# das entidades dura 1 h). Idempotente.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 137-comando-excluir-rh.py [destino]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 137-comando-excluir-rh.py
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

with open(os.path.join(here, "137-sementes-comando-excluir-rh.jsonl"), encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
for seed in seeds:
    index = seed["index"]
    path = "/%s/_doc/%s" % (index, urllib.parse.quote(seed["id"], safe=""))
    source = seed["source"]
    status, answer = call("PUT", path + "?refresh=true", source)
    status, written = call("GET", path)
    ok = status == 200 and written.get("_source") == source
    failures += 0 if ok else 1
    print("%-34s %s %s" % (index, seed["id"][:42], "ok" if ok else "FALHOU"))
print("sementes: %d" % len(seeds))
sys.exit(1 if failures else 0)
