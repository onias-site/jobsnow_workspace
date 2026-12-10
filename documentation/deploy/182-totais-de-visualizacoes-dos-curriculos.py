# Totais de visualizacoes dos curriculos num grupo unico (2026-12-10): um contador novo em jn_grouper
# (@CcpEntityGrouperChildCounter de vis_viewed_resume com JnGrouperChildPreferredCounterOnBothSidesEntityBeforeWrite, um
# historico como o do script 108: cada recrutador conta 1 vez por curriculo, desativar ou apagar a visualizacao nao
# desconta, rever ou voltar da gemea nao soma de novo):
#   parentName vis_virtual_resume_views_totals, parentJson {"counter": "resumeViews"}, childName vis_viewed_resume,
#   child ["{\"<chave>\":n,...}"], childCount = numero de chaves. Um grupo so, disputado por todos os curriculos.
#   A chave de um curriculo e o seu id no vis_resume; enquanto o LinkedIn dele estiver em vis_allow_linkedin_viewing,
#   a chave e o endereco legivel, no lugar dos ids dos curriculos que o usam (com o maior dos totais deles, que contam
#   as mesmas visualizacoes).
# Desde 2026-12-10 o curriculo inativo nao conta: as chaves dele ficam em child[1], a parte inativa do grupo, que
# nada le nem conta; o apagado sai do grupo.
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


# cada visualizacao (um recrutador x um LinkedIn) conta 1 para cada curriculo do LinkedIn, na parte da situacao dele,
# sob o endereco liberado ou o id do curriculo
active = {}
inactive = {}
for index in VIEW_INDEXES:
    total = 0
    without_resume = 0
    for hit in scroll(index, {"size": 2000, "_source": ["linkedin"]}):
        total += 1
        linkedin_hash = hit["_source"].get("linkedin")
        targets = set()
        for hashed_email in emails_by_linkedin_hash.get(linkedin_hash, []):
            if hashed_email not in resume_by_email:
                continue
            side, address = resume_by_email[hashed_email]
            targets.add((side, resume_key(hashed_email, address)))
        if not targets:
            without_resume += 1
            continue
        for side, key in targets:
            counters = active if side == "ativo" else inactive
            counters[key] = counters.get(key, 0) + 1
    print(index, "visualizacoes:", total, f"(de LinkedIn sem curriculo: {without_resume})")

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
    print("nenhuma visualizacao: grupo apagado (%s)" % status)
    sys.exit(0)
status, answer = call("PUT", path + "?refresh=true", group)
status, written = call("GET", path)
ok = status == 200 and written.get("_source") == group
print("grupo", group_id, "OK" if ok else "FALHOU %s" % answer)
print("cache das entidades: 1 h")
sys.exit(0 if ok else 1)
