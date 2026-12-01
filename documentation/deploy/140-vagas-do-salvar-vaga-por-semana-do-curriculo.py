# Vagas do /salvarVaga por curriculo e semana (2026-12-01).
# Desde 2026-12-01 cada vis_job_posting guarda em resumeIds os ids dos curriculos (SHA-1 do e-mail) que a busca dos
# filtros dele achou, e e filho do grupo de VisEntityVirtualResumeJobPostingWeek (parentName
# vis_virtual_resume_job_posting_week, parentJson {"year", "week", "resumeId"}) de cada um desses curriculos na semana da
# gravacao (regra brasileira: a semana comeca no domingo, a semana 1 e a do 1o de janeiro, o ano e o da semana). O filho
# e o texto JSON {"description", "timestamp", "id"}, id = _id do documento da vaga. Assim o dono do curriculo le, semana a
# semana, as vagas que acharam o curriculo, mesmo depois de a vaga (descartavel por dia) sumir.
#
# Este script:
#   1. acrescenta o campo resumeIds (keyword) ao mapeamento de vis_job_posting (strict: sem ele a gravacao falha);
#   2. para cada vis_job_posting ja gravado, recalcula os ids dos curriculos da busca dele e os grava no registro;
#   3. poe a vaga nos grupos semanais desses curriculos em jn_grouper.
# Os ids sao recalculados como a busca de curriculos/buscar (VisBusinessResumesOfTheFilters) faz para uma vaga do
# /salvarVaga (area de tecnologia, as habilidades obrigatorias, nenhum outro filtro): o id do filtro vem do
# linkToShowResumes (filtro=...), as habilidades vem do json do vis_resume_filter desse id e o universo sao os filhos dos
# grupos de vis_virtual_ddd_resume_type_grouper da area 1 (cada filho traz o e-mail em hash e a lista skill do curriculo).
# Cada habilidade obrigatoria vale ela ou qualquer descendente dela no dicionario atual (vis_skill_dictionary ->
# vis_skill, a lista parent de cada habilidade), e a habilidade que tem outra obrigatoria abaixo dela sai, por ser larga
# demais, como em putSkills; o curriculo precisa de uma alternativa de cada. Os curriculos podem ter mudado desde a
# gravacao da vaga: a contagem recalculada e comparada com o resumesCount gravado e a diferenca e impressa (a vaga e
# gravada assim mesmo, com os curriculos de agora).
# Idempotente: o mapeamento e so acrescimo, o resumeIds e sobrescrito e um filho com o mesmo id nao e repetido.
# Ordem: (a) ANTES do deploy dos consumidores, so o mapeamento (--so-mapeamento): o indice e strict, e a fila de
# vis_job_posting com o codigo novo grava resumeIds, que seria recusado; (b) DEPOIS do deploy, o script inteiro, para as
# vagas gravadas antes dele (as gravadas depois ja entram pela fila; o script nao as repete).
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 140-vagas-do-salvar-vaga-por-semana-do-curriculo.py -Argumentos --so-mapeamento  (a)
#      powershell -File com-tunel-de-producao.ps1 -Script 140-vagas-do-salvar-vaga-por-semana-do-curriculo.py  (b)
#      ou: ES_DESTINO_AUTH=<valor> python 140-vagas-do-salvar-vaga-por-semana-do-curriculo.py [destino] [--so-mapeamento]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens e ids de vaga; nao imprime e-mails nem textos.
import datetime
import hashlib
import json, time
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

JOB_POSTING_INDEX = "vis_job_posting"
FILTER_INDEX = "vis_resume_filter"
GROUPER_INDEX = "jn_grouper"
WEEK_PARENT = "vis_virtual_resume_job_posting_week"
DDD_PARENT = "vis_virtual_ddd_resume_type_grouper"
TECHNOLOGY = 1

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
only_mapping = "--so-mapeamento" in sys.argv
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# America/Sao_Paulo nao tem horario de verao desde 2019
SAO_PAULO = datetime.timezone(datetime.timedelta(hours=-3))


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
status, answer = call("PUT", "/" + JOB_POSTING_INDEX + "/_mapping", {"properties": {"resumeIds": {"type": "keyword"}}})
if status != 200:
    print("falha ao acrescentar resumeIds ao mapeamento", status, answer)
    sys.exit(1)
status, mapping = call("GET", "/" + JOB_POSTING_INDEX + "/_mapping")
mapped = mapping[JOB_POSTING_INDEX]["mappings"]["properties"].get("resumeIds", {}).get("type")
print("mapeamento de resumeIds em", JOB_POSTING_INDEX + ":", mapped)
if mapped != "keyword":
    sys.exit(1)
if only_mapping:
    sys.exit(0)

# o universo da busca: os curriculos ativos da area de tecnologia, e-mail em hash -> habilidades
skills_by_email = {}
ddd_groups = {"size": 200, "query": {"bool": {"filter": [{"term": {"parentName": DDD_PARENT}}, {"term": {"childName": "vis_resume"}}]}}}
for hit in scroll(GROUPER_INDEX, ddd_groups):
    source = hit["_source"]
    if int(float(source.get("parentJson", {}).get("resumeType", 0))) != TECHNOLOGY:
        continue
    for child_text in source.get("child") or []:
        child = json.loads(child_text)
        if child.get("email"):
            skills_by_email[child["email"]] = set(child.get("skill") or [])
print("curriculos de tecnologia nos grupos de ddd:", len(skills_by_email))

# a hierarquia do dicionario: os filhos de cada habilidade (quem a tem na lista parent), em maiusculas
status, dictionaries = call("POST", "/vis_skill_dictionary/_search", {"size": 1, "query": {"term": {"dictionaryName": "skills"}}})
skill_ids = dictionaries["hits"]["hits"][0]["_source"].get("skillIds") or [] if status == 200 and dictionaries["hits"]["hits"] else []
if skill_ids:
    skill_records = []
    for start in range(0, len(skill_ids), 500):
        status, found = call("POST", "/vis_skill/_mget", {"ids": skill_ids[start:start + 500]})
        skill_records += [doc["_source"] for doc in found.get("docs", []) if doc.get("found")]
else:
    skill_records = [hit["_source"] for hit in scroll("vis_skill", {"size": 500, "_source": ["skill", "parent"]})]
children_by_skill = {}
for record in skill_records:
    for parent in record.get("parent") or []:
        children_by_skill.setdefault(parent.upper(), set()).add(record["skill"].upper())
print("habilidades do dicionario:", len(skill_records))


def skill_and_descendants(skill):
    found = {skill}
    pending = [skill]
    while pending:
        for child in children_by_skill.get(pending.pop(), ()):
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


def resumes_of_the_skills(required):
    # VisBusinessResumesOfTheFilters.putSkills + hasTheSkills do map.painless
    upper = list(dict.fromkeys(skill.upper() for skill in required))
    alternatives_of_each = []
    for skill in upper:
        alternatives = skill_and_descendants(skill)
        if any(other != skill and other in alternatives for other in upper):
            continue
        alternatives_of_each.append(alternatives)
    return sorted(email for email, skills in skills_by_email.items() if all(skills & alternatives for alternatives in alternatives_of_each))


# 2 e 3. cada vaga ja gravada
print("vaga (_id)\tsemana\tresumesCount gravado\tcurriculos agora\tgrupos gravados")
job_postings = 0
groups_written = 0
for hit in list(scroll(JOB_POSTING_INDEX, {"size": 200})):
    job_postings += 1
    record_id = hit["_id"]
    source = hit["_source"]
    link = source.get("linkToShowResumes") or ""
    timestamp = source.get("timestamp")
    resume_ids = []
    if "filtro=" in link and timestamp:
        filter_id = link.split("filtro=", 1)[1].split("&", 1)[0]
        status, found = call("POST", "/" + FILTER_INDEX + "/_search", {"size": 1, "query": {"term": {"id": filter_id}}})
        filter_hits = found.get("hits", {}).get("hits", []) if status == 200 else []
        if not filter_hits:
            print(record_id, "\tsem vis_resume_filter do id", filter_id, "(expirou?): fica sem resumeIds")
        else:
            skills = [item["skill"] for item in filter_hits[0]["_source"]["json"].get("skill") or []]
            resume_ids = resumes_of_the_skills(skills)
    if not timestamp:
        print(record_id, "\tsem timestamp: nenhum grupo")
        continue

    status, answer = call("POST", "/" + JOB_POSTING_INDEX + "/_update/" + urllib.parse.quote(record_id, safe=""), {"doc": {"resumeIds": resume_ids}})
    if status != 200:
        failures += 1
        print(record_id, "\tfalha ao gravar resumeIds", status, answer.get("error", {}).get("type"))
        continue

    year, week = year_and_week(timestamp)
    child = json.dumps({"description": source["description"], "timestamp": int(timestamp), "id": record_id}, ensure_ascii=False, separators=(",", ":"))
    child_key = json.dumps({"id": record_id}, separators=(",", ":"))[1:-1]
    written = 0
    for resume_id in resume_ids:
        parent_json = {"year": year, "week": week, "resumeId": resume_id}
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
    print(f"{record_id}\t{year}{week:02d}\t{source.get('resumesCount')}\t{len(resume_ids)}\t{written}")

# conferencia
call("POST", "/" + GROUPER_INDEX + "/_refresh")
call("POST", "/" + JOB_POSTING_INDEX + "/_refresh")
status, count = call("POST", "/" + GROUPER_INDEX + "/_count", {"query": {"term": {"parentName": WEEK_PARENT}}})
print("vagas:", job_postings, "| filhos nos grupos semanais:", groups_written, "| grupos semanais em", GROUPER_INDEX + ":", count.get("count"))
print("OK" if failures == 0 else f"FALHAS: {failures}")
sys.exit(0 if failures == 0 else 1)
