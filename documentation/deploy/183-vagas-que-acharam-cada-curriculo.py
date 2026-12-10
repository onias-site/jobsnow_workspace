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

# 1. o LinkedIn de cada curriculo ativo, pelo SHA-1 do e-mail
linkedin_by_email = {}
for hit in scroll("vis_resume", {"size": 2000, "_source": ["email", "linkedinAddress"]}):
    source = hit["_source"]
    if source.get("email") and source.get("linkedinAddress"):
        linkedin_by_email[source["email"]] = source["linkedinAddress"]
print("vis_resume curriculos:", len(linkedin_by_email))

# 2. os enderecos liberados, legiveis
allowed = {hit["_source"]["linkedinAddress"] for hit in scroll(ALLOW_INDEX, {"size": 2000, "_source": ["linkedinAddress"]})}
print(ALLOW_INDEX, "enderecos:", len(allowed))

# 3. as vagas distintas de cada chave, pelos grupos de curriculo e semana
job_postings_by_key = {}
groups = 0
for hit in scroll(GROUPER, {"size": 1000, "_source": ["parentJson", "child"], "query": {"bool": {"filter": [
        {"term": {"parentName": WEEK_PARENT_NAME}}, {"term": {"childName": CHILD_NAME}}]}}}):
    groups += 1
    hashed_email = hit["_source"]["parentJson"]["resumeId"]
    address = linkedin_by_email.get(hashed_email)
    key = address if address in allowed else ccp_id({"email": hashed_email})
    ids = job_postings_by_key.setdefault(key, set())
    for child in hit["_source"].get("child") or []:
        ids.add(json.loads(child)["id"])
print(WEEK_PARENT_NAME, "grupos:", groups)

# 4. endereco liberado ainda sem vaga entra com 0 (o grupo decide a chave pela presenca dela)
count_by_key = {key: len(ids) for key, ids in job_postings_by_key.items()}
for address in allowed:
    count_by_key.setdefault(address, 0)

parent_id = ccp_id(PARENT_JSON)
group_id = ccp_id({"parentId": parent_id, "parentName": PARENT_NAME, "childName": CHILD_NAME})
counters = "{" + ",".join('"%s":%d' % (key, count) for key, count in count_by_key.items()) + "}"
group = {
    "parentId": parent_id,
    "parentName": PARENT_NAME,
    "childName": CHILD_NAME,
    "parentJson": PARENT_JSON,
    "child": [counters],
    "childCount": len(count_by_key),
}
print("chaves:", len(count_by_key), "| enderecos liberados entre elas:", len([k for k in count_by_key if k in allowed]),
      "| vagas por curriculo somadas:", sum(count_by_key.values()))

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
