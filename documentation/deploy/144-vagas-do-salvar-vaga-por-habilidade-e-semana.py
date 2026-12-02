# Vagas do /salvarVaga por habilidade e semana (2026-12-02).
# Desde 2026-12-02 cada vis_job_posting guarda em skills as habilidades do texto (cada uma achada e os pais dela, so as
# que o dicionario tem como habilidade propria: VisBusinessFindTheSkillsOfTheJobPosting) e e filho do grupo de
# VisEntityVirtualSkillJobPostingWeek (parentName vis_virtual_skill_job_posting_week, parentJson {"year", "week",
# "skill"}, a habilidade em maiusculas) de cada uma dessas habilidades na semana da gravacao (regra brasileira: a semana comeca no domingo, a semana 1
# e a do 1o de janeiro, o ano e o da semana). O filho e o texto JSON {"timestamp", "id"}, id = _id do documento da vaga.
#
# Este script:
#   1. acrescenta o campo skills (keyword) ao mapeamento de vis_job_posting (strict: sem ele a gravacao falha);
#   2. para cada vis_job_posting ja gravado sem skills, acha as habilidades do texto e as grava no registro;
#   3. poe a vaga nos grupos semanais dessas habilidades em jn_grouper.
# As habilidades do texto vem da mesma busca de skills/fromText, pela API vis local (http://localhost:8081, dicionario
# restaurado de producao toda manha), cada habilidade achada e os pais dela, filtradas pelas habilidades do dicionario de
# producao (vis_skill_dictionary -> vis_skill).
# Idempotente: o mapeamento e so acrescimo, o skills e sobrescrito e um filho com o mesmo id nao e repetido.
# Ordem: (a) ANTES do deploy dos consumidores, so o mapeamento (--so-mapeamento): o indice e strict, e a fila de
# vis_job_posting com o codigo novo grava skills, que seria recusado; (b) DEPOIS do deploy, o script inteiro, para as
# vagas gravadas antes dele (as gravadas depois ja entram pela fila, com skills; o script nao as repete).
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 144-vagas-do-salvar-vaga-por-habilidade-e-semana.py -Argumentos --so-mapeamento  (a)
#      powershell -File com-tunel-de-producao.ps1 -Script 144-vagas-do-salvar-vaga-por-habilidade-e-semana.py  (b)
#      ou: ES_DESTINO_AUTH=<valor> python 144-vagas-do-salvar-vaga-por-habilidade-e-semana.py [destino] [--so-mapeamento]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, ids de vaga e habilidades; nao imprime e-mails nem textos.
import datetime
import hashlib
import json, time
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

JOB_POSTING_INDEX = "vis_job_posting"
GROUPER_INDEX = "jn_grouper"
WEEK_PARENT = "vis_virtual_skill_job_posting_week"
SKILLS_API = "http://localhost:8081/skills/fromText"

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
only_mapping = "--so-mapeamento" in sys.argv
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# America/Sao_Paulo nao tem horario de verao desde 2019
SAO_PAULO = datetime.timezone(datetime.timedelta(hours=-3))


def send(url, method, body, with_auth):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if with_auth and auth:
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
            print("chamada", method, url[:80], "falhou (", error, "); repetindo", flush=True)
            time.sleep(10)


def call(method, path, body=None):
    return send(target_url + path, method, body, True)


def ccp_sha1(text):
    # BigInteger com sinal, em hexadecimal, sem os zeros a esquerda (CcpHashDecorator.asString)
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return format(int.from_bytes(digest, "big", signed=True), "x")


def ccp_id(primary_key):
    values = [str(primary_key[name]) for name in sorted(primary_key)]
    return ccp_sha1(", ".join(values))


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


def path_of(index, document_id):
    return "/" + index + "/_doc/" + urllib.parse.quote(document_id, safe="")


def year_and_week(timestamp):
    # CcpEntityExpurgableOptions.weekly: YYYYww pela regra brasileira (domingo a sabado, semana 1 = a do 1o de janeiro)
    day = datetime.datetime.fromtimestamp(timestamp / 1000, SAO_PAULO).date()
    sunday = day - datetime.timedelta(days=(day.weekday() + 1) % 7)
    saturday = sunday + datetime.timedelta(days=6)
    if saturday.year != sunday.year:
        return saturday.year, 1
    first_of_january = datetime.date(sunday.year, 1, 1)
    first_sunday = first_of_january - datetime.timedelta(days=(first_of_january.weekday() + 1) % 7)
    return sunday.year, (sunday - first_sunday).days // 7 + 1


def group_id_of(parent_name, child_name, parent_id):
    return ccp_id({"parentId": parent_id, "parentName": parent_name, "childName": child_name})


failures = 0

# 1. o campo novo
status, answer = call("PUT", "/" + JOB_POSTING_INDEX + "/_mapping", {"properties": {"skills": {"type": "keyword"}}})
if status != 200:
    print("falha ao acrescentar skills ao mapeamento", status, answer)
    sys.exit(1)
status, mapping = call("GET", "/" + JOB_POSTING_INDEX + "/_mapping")
mapped = mapping[JOB_POSTING_INDEX]["mappings"]["properties"].get("skills", {}).get("type")
print("mapeamento de skills em", JOB_POSTING_INDEX + ":", mapped)
if mapped != "keyword":
    sys.exit(1)
if only_mapping:
    sys.exit(0)

# as habilidades proprias do dicionario do destino (VisSkillWordsInMemory.hasTheSkill)
status, dictionaries = call("POST", "/vis_skill_dictionary/_search", {"size": 1, "query": {"term": {"dictionaryName": "skills"}}})
skill_ids = dictionaries["hits"]["hits"][0]["_source"].get("skillIds") or [] if status == 200 and dictionaries["hits"]["hits"] else []
if skill_ids:
    skill_records = []
    for start in range(0, len(skill_ids), 500):
        status, found = call("POST", "/vis_skill/_mget", {"ids": skill_ids[start:start + 500]})
        skill_records += [doc["_source"] for doc in found.get("docs", []) if doc.get("found")]
else:
    skill_records = [hit["_source"] for hit in scroll("vis_skill", {"size": 500, "_source": ["skill"]})]
dictionary_skills = {record["skill"].upper() for record in skill_records}
print("habilidades do dicionario:", len(dictionary_skills))
if not dictionary_skills:
    sys.exit(1)


def skills_of_the_text(description):
    # VisBusinessFindTheSkillsOfTheJobPosting: cada habilidade achada e os pais dela, uma vez cada, na ordem achada
    status, answer = send(SKILLS_API, "POST", {"text": description}, False)
    if status != 200:
        raise RuntimeError("skills/fromText respondeu " + str(status))
    found = []
    for item in answer.get("skill") or []:
        for name in [item["skill"]] + list(item.get("parent") or []):
            if name not in found:
                found.append(name)
    return [name for name in found if name.upper() in dictionary_skills]


# 2 e 3. cada vaga ja gravada
print("vaga (_id)\tsemana\thabilidades\tgrupos gravados")
job_postings = 0
groups_written = 0
for hit in list(scroll(JOB_POSTING_INDEX, {"size": 200})):
    job_postings += 1
    record_id = hit["_id"]
    source = hit["_source"]
    timestamp = source.get("timestamp")
    if not timestamp:
        print(record_id, "\tsem timestamp: nenhum grupo")
        continue
    skills = source.get("skills")
    if skills is None:
        skills = skills_of_the_text(source["description"])
        status, answer = call("POST", "/" + JOB_POSTING_INDEX + "/_update/" + urllib.parse.quote(record_id, safe=""), {"doc": {"skills": skills}})
        if status != 200:
            failures += 1
            print(record_id, "\tfalha ao gravar skills", status, answer.get("error", {}).get("type"))
            continue

    year, week = year_and_week(timestamp)
    child = json.dumps({"timestamp": int(timestamp), "id": record_id}, ensure_ascii=False, separators=(",", ":"))
    child_key = json.dumps({"id": record_id}, separators=(",", ":"))[1:-1]
    written = 0
    # VisJobPostingSkillWeekCombinations: a habilidade do grupo em maiusculas, uma vez cada
    for skill in dict.fromkeys(name.upper() for name in skills):
        parent_json = {"year": year, "week": week, "skill": skill}
        parent_id = ccp_id(parent_json)
        group_id = group_id_of(WEEK_PARENT, JOB_POSTING_INDEX, parent_id)
        status, stored = call("GET", path_of(GROUPER_INDEX, group_id))
        children = stored["_source"].get("child") or [] if status == 200 else []
        if any(child_key in existing for existing in children):
            written += 1
            continue
        children = children + [child]
        group = {"parentId": parent_id, "parentName": WEEK_PARENT, "childName": JOB_POSTING_INDEX, "parentJson": parent_json, "child": children, "childCount": len(children)}
        status, answer = call("PUT", path_of(GROUPER_INDEX, group_id), group)
        if status not in (200, 201):
            failures += 1
            print(record_id, "\tfalha ao gravar um grupo", status, answer.get("error", {}).get("type"))
            continue
        written += 1
    groups_written += written
    print(f"{record_id}\t{year}{week:02d}\t{','.join(skills)}\t{written}")

# conferencia
call("POST", "/" + GROUPER_INDEX + "/_refresh")
call("POST", "/" + JOB_POSTING_INDEX + "/_refresh")
status, count = call("POST", "/" + GROUPER_INDEX + "/_count", {"query": {"term": {"parentName": WEEK_PARENT}}})
print("vagas:", job_postings, "| filhos nos grupos semanais:", groups_written, "| grupos semanais em", GROUPER_INDEX + ":", count.get("count"))
print("OK" if failures == 0 else f"FALHAS: {failures}")
sys.exit(0 if failures == 0 else 1)
