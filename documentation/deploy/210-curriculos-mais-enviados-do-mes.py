# Curriculos mais enviados do mes (2026-12-21): um contador novo em jn_grouper, escrito pelo ultimo business antes do
# save de vis_job_posting (VisBusinessSendTheResumesOfTheJobPosting): depois de enviar o e-mail de curriculos a cada
# recrutador do texto, cada curriculo que os e-mails enviados mostraram conta 1 para a vaga (uma vez por vaga, por mais
# recrutadores que o tenham recebido), no grupo do mes do envio. A aba "Mais enviados do mes" da tela Rankings le o
# grupo do mes corrente.
#   parentName vis_virtual_resume_emailed_job_posting_totals, parentJson {"counter": "resumeEmailedJobPostings",
#   "monthYear": "yyyyMM"}, childName vis_job_posting, child ["{\"<chave>\":n,...}"], childCount = numero de chaves.
#   A chave e a mesma do script 183: o id do curriculo no vis_resume, ou o endereco legivel do LinkedIn liberado.
# RETROATIVO E ESTIMATIVA (teto): os envios do passado nao ficaram registrados por curriculo. Este script recalcula do
# zero o grupo de um mes (o corrente, ou --mes=AAAAMM) a partir dos grupos vis_virtual_resume_job_posting_week (desde
# 2026-12-01): conta, por chave, as vagas distintas do mes que acharam o curriculo e cujo texto tem um e-mail (so essas
# geram o e-mail aos recrutadores). Nao reproduz as regras de compatibilidade (RRC), as supressoes, o limite diario
# por recrutador nem o corte de 30 curriculos por e-mail do passado.
# Roda DEPOIS do deploy dos consumidores que contam ao vivo; rodar de novo sobrescreve o grupo (idempotente), inclusive
# o que foi contado ao vivo, com a estimativa.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 210-curriculos-mais-enviados-do-mes.py
#      ou: ES_DESTINO_AUTH=<valor> python 210-curriculos-mais-enviados-do-mes.py [destino] [--simular] [--mes=AAAAMM]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, sem dados pessoais.
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

PARENT_NAME = "vis_virtual_resume_emailed_job_posting_totals"
CHILD_NAME = "vis_job_posting"
WEEK_PARENT_NAME = "vis_virtual_resume_job_posting_week"
GROUPER = "jn_grouper"
ALLOW_INDEX = "vis_allow_linkedin_viewing"

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
simulate = "--simular" in sys.argv[1:]
# o mes carregado, yyyyMM: --mes=AAAAMM, ou o mes corrente (hora local, a do Brasil, como a JVM dos consumidores)
month_options = [argument[len("--mes="):] for argument in sys.argv[1:] if argument.startswith("--mes=")]
MONTH = month_options[0] if month_options else datetime.datetime.now().strftime("%Y%m")
PARENT_JSON = {"counter": "resumeEmailedJobPostings", "monthYear": MONTH}
# um e-mail no texto da vaga: so a vaga com e-mail gera o e-mail de curriculos aos recrutadores
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=120) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def java_sha1(text):
    # CcpHashDecorator SHA1: BigInteger com sinal em hexadecimal, sem zeros a esquerda (nunca o hexdigest)
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return format(int.from_bytes(digest, "big", signed=True), "x")


def ccp_id(primary_key):
    # CcpEntity.calculateId: SHA-1 dos valores da chave em ordem de nome, unidos por ", "
    text = ", ".join(str(primary_key[name]) for name in sorted(primary_key))
    return java_sha1(text)


def scroll(index, body):
    status, page = call("POST", "/" + index + "/_search?scroll=10m", body)
    if status == 404:
        print(index, "nao existe")
        return
    if status != 200:
        print("falha ao ler", index, status)
        sys.exit(1)
    while page["hits"]["hits"]:
        for hit in page["hits"]["hits"]:
            yield hit
        status, page = call("POST", "/_search/scroll", {"scroll": "10m", "scroll_id": page["_scroll_id"]})
    call("DELETE", "/_search/scroll", {"scroll_id": page["_scroll_id"]})


status, cluster = call("GET", "/")
print("destino:", target_url, cluster.get("cluster_name"), "| mes:", MONTH)
status, _ = call("HEAD", "/" + ALLOW_INDEX)
if status == 404:
    print(ALLOW_INDEX, "nao existe")
    sys.exit(1)

# os enderecos liberados, legiveis
allowed = {hit["_source"]["linkedinAddress"] for hit in scroll(ALLOW_INDEX, {"size": 2000, "_source": ["linkedinAddress"]})}
print(ALLOW_INDEX, "enderecos:", len(allowed))

# a situacao de cada curriculo, pelo SHA-1 do e-mail: ativo (vis_resume) ou inativo (vis_inactive_resume); o curriculo
# apagado nao conta (desde 2026-12-10)
resume_by_email = {}
for resume_index, side in (("vis_resume", "ativo"), ("vis_inactive_resume", "inativo")):
    for hit in scroll(resume_index, {"size": 2000, "_source": ["email", "linkedinAddress"]}):
        source = hit["_source"]
        if source.get("email"):
            resume_by_email[source["email"]] = (side, source.get("linkedinAddress") or "")
print("curriculos ativos:", len([1 for side, _ in resume_by_email.values() if side == "ativo"]),
      "| inativos:", len([1 for side, _ in resume_by_email.values() if side == "inativo"]))


def resume_key(hashed_email, address):
    # a chave do curriculo: o endereco legivel quando liberado, senao o id no vis_resume
    return address if address and address in allowed else ccp_id({"email": hashed_email})


# as vagas distintas do mes de cada chave, pelos grupos de curriculo e semana, na parte da situacao do curriculo (o mes
# pelo timestamp da vaga, em milissegundos, na hora local)
job_postings_by_key = {}
groups = 0
other_month = 0
without_email = 0
for hit in scroll(GROUPER, {"size": 1000, "_source": ["parentJson", "child"], "query": {"bool": {"filter": [
        {"term": {"parentName": WEEK_PARENT_NAME}}, {"term": {"childName": CHILD_NAME}}]}}}):
    groups += 1
    hashed_email = hit["_source"]["parentJson"]["resumeId"]
    if hashed_email not in resume_by_email:
        continue
    side, address = resume_by_email[hashed_email]
    ids = job_postings_by_key.setdefault((side, resume_key(hashed_email, address)), set())
    for child in hit["_source"].get("child") or []:
        job_posting = json.loads(child)
        if datetime.datetime.fromtimestamp(job_posting["timestamp"] / 1000).strftime("%Y%m") != MONTH:
            other_month += 1
            continue
        if not EMAIL.search(job_posting.get("description") or ""):
            without_email += 1
            continue
        ids.add(job_posting["id"])
print(WEEK_PARENT_NAME, "grupos:", groups, "| vagas de outro mes:", other_month, "| sem e-mail no texto:", without_email)

active = {key: len(ids) for (side, key), ids in job_postings_by_key.items() if side == "ativo" and ids}
inactive = {key: len(ids) for (side, key), ids in job_postings_by_key.items() if side == "inativo" and ids}

# desde 2026-12-10 quem chama escolhe a chave (o endereco liberado ou o id) e o curriculo inativo nao e contado: nao
# ha mais chaves com 0 (lapide do inativo, endereco liberado sem contagem)
parent_id = ccp_id(PARENT_JSON)
group_id = ccp_id({"parentId": parent_id, "parentName": PARENT_NAME, "childName": CHILD_NAME})


def counters_text(count_by_key):
    return "{" + ",".join('"%s":%d' % (key, count) for key, count in count_by_key.items()) + "}"


# child[0]: os contadores ativos, os unicos lidos; child[1]: os dos curriculos inativos, quando houver
group = {
    "parentId": parent_id,
    "parentName": PARENT_NAME,
    "childName": CHILD_NAME,
    "parentJson": PARENT_JSON,
    "child": [counters_text(active)] + ([counters_text(inactive)] if inactive else []),
    "childCount": len(active),
}
count_by_key = active
print("chaves ativas:", len(active), "| inativas:", len(inactive),
      "| enderecos liberados entre as ativas:", len([k for k in active if k in allowed]),
      "| envios ativos somados:", sum(active.values()))

if simulate:
    print("SIMULACAO: nada gravado")
    sys.exit(0)

path = "/%s/_doc/%s" % (GROUPER, group_id)
if not count_by_key:
    status, _ = call("DELETE", path + "?refresh=true")
    print("nenhum envio: grupo apagado (%s)" % status)
    sys.exit(0)
status, answer = call("PUT", path + "?refresh=true", group)
status, written = call("GET", path)
ok = status == 200 and written.get("_source") == group
print("grupo", group_id, "OK" if ok else "FALHOU %s" % answer)
print("cache das entidades: 1 h")
sys.exit(0 if ok else 1)
