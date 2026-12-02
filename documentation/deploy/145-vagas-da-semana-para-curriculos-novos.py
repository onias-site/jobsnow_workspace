# Vagas da semana para curriculos cadastrados depois delas (2026-12-02).
# Desde 2026-12-02 a aba Posts de "Meus dados -> Minhas vagas" (VisBusinessJobPostingsOfTheResume) mostra tambem as vagas
# do /salvarVaga da semana que teriam achado o curriculo se ele ja existisse: le por id os grupos de
# vis_virtual_skill_job_posting_week de cada habilidade do curriculo e dos pais dela (script 144), le as vagas por id e
# deixa as que o curriculo cobre: cada habilidade de requiredSkills da vaga, ela ou uma abaixo dela na hierarquia.
# Para isso:
#   - vis_job_posting passou de descartavel por dia para descartavel por semana (so codigo: os documentos ja gravados
#     seguem o periodo do dia em que foram gravados e saem no expurgo de sempre);
#   - vis_job_posting ganhou o campo requiredSkills: as habilidades que a busca de curriculos da vaga exigiu
#     (possibleSkills de VisBusinessFindTheMostCoveredSkills).
#
# Este script:
#   1. acrescenta o campo requiredSkills (keyword) ao mapeamento de vis_job_posting (strict: sem ele a gravacao falha);
#   2. para cada vis_job_posting ja gravado sem requiredSkills, grava as habilidades do filtro da busca dele: o id do
#      filtro vem do linkToShowResumes (filtro=...), as habilidades vem do json do vis_resume_filter desse id (a lista
#      skill, que e exatamente o possibleSkills da gravacao).
# Idempotente: o mapeamento e so acrescimo e uma vaga que ja tem requiredSkills nao e tocada.
# Ordem: (a) ANTES do deploy dos consumidores, so o mapeamento (--so-mapeamento); (b) DEPOIS do deploy, o script inteiro.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 145-vagas-da-semana-para-curriculos-novos.py -Argumentos --so-mapeamento  (a)
#      powershell -File com-tunel-de-producao.ps1 -Script 145-vagas-da-semana-para-curriculos-novos.py  (b)
#      ou: ES_DESTINO_AUTH=<valor> python 145-vagas-da-semana-para-curriculos-novos.py [destino] [--so-mapeamento]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, ids de vaga e habilidades; nao imprime e-mails nem textos.
import json, time
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

JOB_POSTING_INDEX = "vis_job_posting"
FILTER_INDEX = "vis_resume_filter"

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
only_mapping = "--so-mapeamento" in sys.argv
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    # o tunel IAP as vezes deixa uma conexao pendurada para sempre: cada chamada tem prazo e e repetida (todas idempotentes)
    for attempt in range(6):
        try:
            with opener.open(request, timeout=120) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            if attempt == 5:
                raise
            print("chamada", method, path[:80], "falhou (", error, "); repetindo", flush=True)
            time.sleep(10)


def scroll(index, body):
    status, page = call("POST", "/" + index + "/_search?scroll=2m", body)
    if status == 404:
        return
    if status != 200:
        print("falha ao ler", index, status, page)
        sys.exit(1)
    while page["hits"]["hits"]:
        for hit in page["hits"]["hits"]:
            yield hit
        status, page = call("POST", "/_search/scroll", {"scroll": "2m", "scroll_id": page["_scroll_id"]})
    call("DELETE", "/_search/scroll", {"scroll_id": page["_scroll_id"]})


failures = 0

# 1. o campo novo
status, answer = call("PUT", "/" + JOB_POSTING_INDEX + "/_mapping", {"properties": {"requiredSkills": {"type": "keyword"}}})
if status != 200:
    print("falha ao acrescentar requiredSkills ao mapeamento", status, answer)
    sys.exit(1)
status, mapping = call("GET", "/" + JOB_POSTING_INDEX + "/_mapping")
mapped = mapping[JOB_POSTING_INDEX]["mappings"]["properties"].get("requiredSkills", {}).get("type")
print("mapeamento de requiredSkills em", JOB_POSTING_INDEX + ":", mapped, flush=True)
if mapped != "keyword":
    sys.exit(1)
if only_mapping:
    sys.exit(0)

# 2. as vagas ja gravadas sem requiredSkills
print("vaga (_id)\trequiredSkills", flush=True)
job_postings = 0
written = 0
without_filter = 0
missing = {"bool": {"must_not": [{"exists": {"field": "requiredSkills"}}]}}
for hit in list(scroll(JOB_POSTING_INDEX, {"size": 200, "query": missing})):
    job_postings += 1
    record_id = hit["_id"]
    link = hit["_source"].get("linkToShowResumes") or ""
    if "filtro=" not in link:
        without_filter += 1
        print(record_id, "\tsem filtro no link: fica sem requiredSkills", flush=True)
        continue
    filter_id = link.split("filtro=", 1)[1].split("&", 1)[0]
    status, found = call("POST", "/" + FILTER_INDEX + "/_search", {"size": 1, "query": {"term": {"id": filter_id}}})
    filter_hits = found.get("hits", {}).get("hits", []) if status == 200 else []
    if not filter_hits:
        without_filter += 1
        print(record_id, "\tsem vis_resume_filter do id", filter_id, "(expirou?): fica sem requiredSkills", flush=True)
        continue
    required = [item["skill"] for item in filter_hits[0]["_source"]["json"].get("skill") or []]
    status, answer = call("POST", "/" + JOB_POSTING_INDEX + "/_update/" + urllib.parse.quote(record_id, safe=""), {"doc": {"requiredSkills": required}})
    if status != 200:
        failures += 1
        print(record_id, "\tfalha ao gravar requiredSkills", status, answer.get("error", {}).get("type"), flush=True)
        continue
    written += 1
    print(f"{record_id}\t{','.join(required)}", flush=True)

# conferencia
call("POST", "/" + JOB_POSTING_INDEX + "/_refresh")
status, count = call("POST", "/" + JOB_POSTING_INDEX + "/_count", {"query": missing})
print("vagas sem requiredSkills antes:", job_postings, "| gravadas:", written, "| sem filtro:", without_filter, "| sem requiredSkills agora:", count.get("count"))
print("OK" if failures == 0 else f"FALHAS: {failures}")
sys.exit(0 if failures == 0 else 1)
