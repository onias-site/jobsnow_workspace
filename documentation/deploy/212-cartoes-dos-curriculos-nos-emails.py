# Layout de cartoes nos e-mails de curriculos (pedido do usuario em 2026-12-21): cada curriculo passa a ser um cartao
# (funcao desejada, senioridade e experiencia, faixa das pretensoes, linhas de rotulo e valor, rodape com visualizacao e
# datas) no lugar da linha da tabela de cinco colunas. Regra "igual" de jn_email_template_message e jn_system_message.
# Grava, de 212-sementes-cartoes-dos-curriculos.jsonl (gerado do codigo por
# documentation/roteiros-de-teste/automacao/DumpResumeCardSeeds.java), so o que difere no destino, com o id do codigo:
#   - 52 textos novos: VisRecruiterResumesTexts.card*, pt e en;
#   - 18 templates: aos recrutadores (diario, vaga do /salvarVaga, vagas cadastradas) com a moldura nova, e aos candidatos
#     (salvo, inativado, reativado, excluido, convite aos legados) so com o estilo novo, pois a previa e o mesmo cartao.
#
# Ordem: rode ANTES do deploy dos consumidores e do cron (o codigo novo busca os textos card*, sem os quais o envio
# falha) e faca o deploy logo em seguida: entre os dois, o codigo antigo manda a tabela antiga sem as bordas. O cache das
# entidades (Memorystore) dura 1 h e nao cai com o deploy: entre os dois, rode 212-limpar-cache-dos-cartoes.py --limpar.
# Sem --gravar so lista o que mudaria. Confere cada registro gravado. Idempotente.
# Uso: & .\com-tunel-de-producao.ps1 -Bloco { python -I .\212-cartoes-dos-curriculos-nos-emails.py [--gravar] }
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; ES local: passe http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
write = "--gravar" in sys.argv[1:]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SEEDS_FILE = os.path.join(here, "212-sementes-cartoes-dos-curriculos.jsonl")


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


def label(source):
    name = source.get("templateId") or source.get("systemMessageName") or ""
    return "%s %s" % (name.split(".")[-1], source.get("language", ""))


status, cluster = call("GET", "/")
if status != 200:
    print("ABORTADO: o destino respondeu", status)
    sys.exit(1)
print("cluster:", cluster.get("cluster_name"))
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
# os textos antes dos templates
seeds.sort(key=lambda seed: seed["index"], reverse=True)
different, failures = [], 0
for seed in seeds:
    path = "/%s/_doc/%s" % (seed["index"], urllib.parse.quote(seed["id"], safe=""))
    status, current = call("GET", path)
    if status not in (200, 404):
        print("ABORTADO: leitura de %s respondeu %s" % (path, status))
        sys.exit(1)
    if status == 200 and current.get("_source") == seed["source"]:
        continue
    different.append((seed, path, "novo" if status == 404 else "diferente"))
print("sementes: %d | a gravar: %d" % (len(seeds), len(different)))
for seed, path, why in different:
    if not write:
        print("  %-26s %-9s %s" % (seed["index"], why, label(seed["source"])))
        continue
    call("PUT", path + "?refresh=true", seed["source"])
    status, written = call("GET", path)
    ok = status == 200 and written.get("_source") == seed["source"]
    failures += 0 if ok else 1
    print("  %-26s %-9s %s %s" % (seed["index"], why, label(seed["source"]), "ok" if ok else "FALHOU"))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
