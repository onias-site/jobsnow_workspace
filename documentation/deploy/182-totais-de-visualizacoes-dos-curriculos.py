# Totais de visualizacoes dos curriculos num grupo unico (2026-12-10): um contador novo em jn_grouper
# (@CcpEntityGrouperChildCounter de vis_viewed_resume com JnGrouperChildPreferredCounterOnBothSidesEntityBeforeWrite, um
# historico como o do script 108: cada recrutador conta 1 vez por curriculo, desativar ou apagar a visualizacao nao
# desconta, rever ou voltar da gemea nao soma de novo):
#   parentName vis_virtual_resume_views_totals, parentJson {"counter": "resumeViews"}, childName vis_viewed_resume,
#   child ["{\"<chave>\":n,...}"], childCount = numero de chaves. Um grupo so, disputado por todos os curriculos.
#   A chave de um curriculo e o seu id no vis_resume; enquanto o LinkedIn dele estiver em vis_allow_linkedin_viewing,
#   a chave e o endereco legivel, no lugar dos ids dos curriculos que o usam (com o maior dos totais deles, que contam
#   as mesmas visualizacoes).
# Este script recalcula o grupo do zero a partir das visualizacoes ja gravadas, nas duas pontas (vis_viewed_resume e
# vis_inactive_viewed_resume), e dos enderecos de vis_allow_linkedin_viewing (o indice do script 181).
# Roda DEPOIS do script 181 e do deploy dos consumidores (antes dele, uma visualizacao gravada pelo codigo antigo nao
# seria contada). Uma visualizacao gravada entre a leitura e a escrita deste script se perde: rodar de novo corrige
# (idempotente, sobrescreve o grupo).
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 182-totais-de-visualizacoes-dos-curriculos.py
#      ou: ES_DESTINO_AUTH=<valor> python 182-totais-de-visualizacoes-dos-curriculos.py [destino] [--simular]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
# Imprime so contagens, sem dados pessoais.
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

PARENT_NAME = "vis_virtual_resume_views_totals"
PARENT_JSON = {"counter": "resumeViews"}
CHILD_NAME = "vis_viewed_resume"
GROUPER = "jn_grouper"
ALLOW_INDEX = "vis_allow_linkedin_viewing"
VIEW_INDEXES = ("vis_viewed_resume", "vis_inactive_viewed_resume")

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

# 1. os e-mails (SHA-1) e o endereco legivel de cada LinkedIn, pelo SHA-1 do endereco (o que a visualizacao guarda)
emails_by_linkedin_hash = {}
address_by_linkedin_hash = {}
for hit in scroll("vis_resume_linkedin", {"size": 2000, "_source": ["linkedinAddress", "emails"]}):
    source = hit["_source"]
    address = source.get("linkedinAddress")
    if address:
        emails_by_linkedin_hash[java_sha1(address)] = source.get("emails") or []
        address_by_linkedin_hash[java_sha1(address)] = address
print("vis_resume_linkedin enderecos:", len(emails_by_linkedin_hash))

# 2. os enderecos liberados, legiveis
allowed = {hit["_source"]["linkedinAddress"] for hit in scroll(ALLOW_INDEX, {"size": 2000, "_source": ["linkedinAddress"]})}
print(ALLOW_INDEX, "enderecos:", len(allowed))

# 3. cada visualizacao (um recrutador x um LinkedIn) conta 1 para o endereco liberado ou para cada curriculo dele
count_by_key = {}
for index in VIEW_INDEXES:
    total = 0
    without_resume = 0
    for hit in scroll(index, {"size": 2000, "_source": ["linkedin"]}):
        total += 1
        linkedin_hash = hit["_source"].get("linkedin")
        emails = emails_by_linkedin_hash.get(linkedin_hash, [])
        if not emails:
            without_resume += 1
            continue
        address = address_by_linkedin_hash[linkedin_hash]
        keys = [address] if address in allowed else [ccp_id({"email": hashed_email}) for hashed_email in emails]
        for key in keys:
            count_by_key[key] = count_by_key.get(key, 0) + 1
    print(index, "visualizacoes:", total, f"(de LinkedIn sem curriculo: {without_resume})")

# 4. endereco liberado ainda sem visualizacao entra com 0 (o grupo decide a chave pela presenca dela)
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
      "| visualizacoes contadas:", sum(count_by_key.values()))

if simulate:
    print("SIMULACAO: nada gravado")
    sys.exit(0)

path = "/%s/_doc/%s" % (GROUPER, group_id)
if not count_by_key:
    status, _ = call("DELETE", path + "?refresh=true")
    print("nenhuma visualizacao: grupo apagado (%s)" % status)
    sys.exit(0)
status, answer = call("PUT", path + "?refresh=true", group)
status, written = call("GET", path)
ok = status == 200 and written.get("_source") == group
print("grupo", group_id, "OK" if ok else "FALHOU %s" % answer)
print("cache das entidades: 1 h")
sys.exit(0 if ok else 1)
