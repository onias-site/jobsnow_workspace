# Vagas do /salvarVaga que acharam cada curriculo, num grupo unico (2026-12-10): um contador novo em jn_grouper, escrito
# pelo after insert de vis_job_posting (VisBusinessCountTheJobPostingInTheResumeTotals): cada vaga inserida conta 1 para
# cada curriculo achado (resumeIds); a recusada nao e inserida e nao conta.
#   parentName vis_virtual_resume_job_posting_totals, parentJson {"counter": "resumeJobPostings"}, childName
#   vis_job_posting, child ["{\"<chave>\":n,...}"], childCount = numero de chaves. Um grupo so, disputado por todos.
#   A chave e o id do curriculo no vis_resume; enquanto o LinkedIn dele estiver em vis_allow_linkedin_viewing, e o
#   endereco legivel, que conta uma vez a vaga que achou varios curriculos do mesmo endereco.
# Os registros de vis_job_posting duram a semana, mas os grupos vis_virtual_resume_job_posting_week (desde 2026-12-01,
# quando resumeIds nasceu) guardam, por curriculo e semana, o id de cada vaga que o achou: este script recalcula o grupo
# do zero a partir deles (vagas distintas por chave).
# Desde 2026-12-10 o curriculo inativo nao conta: as chaves dele ficam em child[1], a parte inativa do grupo, que
# nada le nem conta; o apagado sai do grupo.
# Roda DEPOIS do script 181 e do deploy dos consumidores. Uma vaga contada entre a leitura e a escrita deste script se
# perde: rodar de novo corrige (idempotente, sobrescreve o grupo).
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 183-vagas-que-acharam-cada-curriculo.py
#      ou: ES_DESTINO_AUTH=<valor> python 183-vagas-que-acharam-cada-curriculo.py [destino] [--simular]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, sem dados pessoais.
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

PARENT_NAME = "vis_virtual_resume_job_posting_totals"
PARENT_JSON = {"counter": "resumeJobPostings"}
CHILD_NAME = "vis_job_posting"
WEEK_PARENT_NAME = "vis_virtual_resume_job_posting_week"
GROUPER = "jn_grouper"
ALLOW_INDEX = "vis_allow_linkedin_viewing"

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
simulate = "--simular" in sys.argv[1:]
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
print("destino:", target_url, cluster.get("cluster_name"))
status, _ = call("HEAD", "/" + ALLOW_INDEX)
if status == 404:
    print(ALLOW_INDEX, "nao existe: rode antes o script 181")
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


# as vagas distintas de cada chave, pelos grupos de curriculo e semana, na parte da situacao do curriculo
job_postings_by_key = {}
groups = 0
for hit in scroll(GROUPER, {"size": 1000, "_source": ["parentJson", "child"], "query": {"bool": {"filter": [
        {"term": {"parentName": WEEK_PARENT_NAME}}, {"term": {"childName": CHILD_NAME}}]}}}):
    groups += 1
    hashed_email = hit["_source"]["parentJson"]["resumeId"]
    if hashed_email not in resume_by_email:
        continue
    side, address = resume_by_email[hashed_email]
    ids = job_postings_by_key.setdefault((side, resume_key(hashed_email, address)), set())
    for child in hit["_source"].get("child") or []:
        ids.add(json.loads(child)["id"])
print(WEEK_PARENT_NAME, "grupos:", groups)

active = {key: len(ids) for (side, key), ids in job_postings_by_key.items() if side == "ativo"}
inactive = {key: len(ids) for (side, key), ids in job_postings_by_key.items() if side == "inativo"}

# o curriculo inativo que nunca contou fica na parte inativa com 0 (nada o conta enquanto estiver inativo); o
# endereco liberado ainda sem contagem entra com 0 na parte ativa (o grupo decide a chave pela presenca dela)
for hashed_email, (side, address) in resume_by_email.items():
    key = resume_key(hashed_email, address)
    if side == "inativo" and key not in active:
        inactive.setdefault(key, 0)
for address in allowed:
    if address not in inactive:
        active.setdefault(address, 0)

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
      "| contagens ativas somadas:", sum(active.values()))

if simulate:
    print("SIMULACAO: nada gravado")
    sys.exit(0)

path = "/%s/_doc/%s" % (GROUPER, group_id)
if not count_by_key:
    status, _ = call("DELETE", path + "?refresh=true")
    print("nenhuma vaga: grupo apagado (%s)" % status)
    sys.exit(0)
status, answer = call("PUT", path + "?refresh=true", group)
status, written = call("GET", path)
ok = status == 200 and written.get("_source") == group
print("grupo", group_id, "OK" if ok else "FALHOU %s" % answer)
print("cache das entidades: 1 h")
sys.exit(0 if ok else 1)
