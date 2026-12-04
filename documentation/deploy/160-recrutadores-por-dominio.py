# Contador de recrutadores por dominio em jn_grouper (2026-12-04), @CcpEntityGrouperChildCounter de vis_recruiter com
# JnGrouperChildCurrentCounterEntityBeforeWrite (o estado atual, so os recrutadores ativos, lado principal):
#   parentName vis_virtual_recruiter_domain_counter, parentJson {"domain": "<dominio em minusculas>"}, childName
#   vis_recruiter, child ["{\"recruiters\":n}"], um grupo por dominio. Os dominios nao profissionais
#   (NONPROFESSIONALDOMAINS de jn_system_parameter) contam todos no grupo {"domain": "freelancer"}.
# Este script recalcula do zero os grupos a partir dos recrutadores ja gravados: apaga os grupos desse parentName e
# grava um por dominio. Roda DEPOIS do deploy da vis, dos consumidores e do cron (antes dele, um recrutador gravado pelo
# codigo antigo nao seria contado). Idempotente. Grava tambem o resumo do grafico "Empresas com mais recrutadores" da tela
# Curiosidades (vis_virtual_recruiter_domain_ranking, 7 dominios + others), que o job jobsnow-reenvio-token-login refaz de
# hora em hora (VisBusinessRankTheRecruiterDomains); o job novo so entra no ar com o deploy do cron.
# Uso: powershell -File com-tunel-de-producao.ps1 -Script 160-recrutadores-por-dominio.py
#      ou: ES_DESTINO_AUTH=<valor> python 160-recrutadores-por-dominio.py [destino]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://localhost:9200)
# Imprime so contagens e os maiores dominios, sem e-mails.
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PARENT_NAME = "vis_virtual_recruiter_domain_counter"
CHILD_NAME = "vis_recruiter"
FREELANCER = "freelancer"

target_url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None, ndjson=None):
    data = ndjson.encode("utf-8") if ndjson is not None else (None if body is None else json.dumps(body).encode("utf-8"))
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/x-ndjson" if ndjson is not None else "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def ccp_id(primary_key):
    # CcpEntity.calculateId: SHA-1 dos valores da chave em ordem de nome, BigInteger com sinal em hexadecimal
    text = ", ".join(str(primary_key[name]) for name in sorted(primary_key))
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    return format(int.from_bytes(digest, "big", signed=True), "x")


def scroll(index, body):
    status, page = call("POST", "/" + index + "/_search?scroll=10m", body)
    if status != 200:
        print("falha ao ler", index, status)
        sys.exit(1)
    while page["hits"]["hits"]:
        for hit in page["hits"]["hits"]:
            yield hit
        status, page = call("POST", "/_search/scroll", {"scroll": "10m", "scroll_id": page["_scroll_id"]})
    call("DELETE", "/_search/scroll", {"scroll_id": page["_scroll_id"]})


status, found = call("POST", "/jn_system_parameter/_search",
                     {"size": 1, "query": {"term": {"systemMessageName": "NONPROFESSIONALDOMAINS"}}})
hits = found.get("hits", {}).get("hits", [])
if not hits:
    raise SystemExit("jn_system_parameter sem NONPROFESSIONALDOMAINS")
non_professional = {domain.lower() for domain in hits[0]["_source"].get("message", [])}

# VisViewedResumeRecruiterDomain: o texto apos o @ do e-mail, em minusculas; nao profissional = freelancer
counts = {}
total = 0
without = 0
for hit in scroll("vis_recruiter", {"size": 2000, "_source": ["email"]}):
    total += 1
    email = hit["_source"].get("email") or ""
    if "@" not in email:
        without += 1
        continue
    domain = email[email.index("@") + 1:].lower()
    key = FREELANCER if domain in non_professional else domain
    counts[key] = counts.get(key, 0) + 1
print("vis_recruiter registros:", total, f"(sem e-mail: {without})", "dominios:", len(counts))

status, answer = call("POST", "/jn_grouper/_delete_by_query?refresh=true&conflicts=proceed",
                      {"query": {"term": {"parentName": PARENT_NAME}}})
if status != 200:
    raise SystemExit(f"falha ao apagar os grupos antigos {status}")
print("grupos antigos apagados:", answer.get("deleted"))

lines = []
for domain, recruiters in counts.items():
    parent_json = {"domain": domain}
    parent_id = ccp_id(parent_json)
    group_key = {"parentId": parent_id, "parentName": PARENT_NAME, "childName": CHILD_NAME}
    group = dict(group_key, parentJson=parent_json,
                 child=[json.dumps({"recruiters": recruiters}, separators=(",", ":"))], childCount=1)
    lines.append(json.dumps({"index": {"_index": "jn_grouper", "_id": ccp_id(group_key)}}))
    lines.append(json.dumps(group))

failures = 0
BATCH = 2000
for start in range(0, len(lines), BATCH):
    ndjson = "\n".join(lines[start:start + BATCH]) + "\n"
    status, answer = call("POST", "/_bulk?refresh=true", ndjson=ndjson)
    if status != 200:
        raise SystemExit(f"falha no bulk {status}")
    failures += sum(1 for item in answer.get("items", []) if item["index"].get("status", 500) >= 300)
print("grupos gravados:", len(counts) - failures, "falhas:", failures)

# o resumo lido pela tela Curiosidades (o primeiro grafico, "Empresas com mais recrutadores"): os 7 dominios com mais
# recrutadores e a soma dos demais em "others", como VisBusinessRankTheRecruiterDomains faz de hora em hora
ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
ranking = dict(ranked[:7])
others = sum(recruiters for _, recruiters in ranked[7:])
if others:
    ranking["others"] = others
ranking_parent = {"counter": "domain"}
ranking_key = {"parentId": ccp_id(ranking_parent), "parentName": "vis_virtual_recruiter_domain_ranking", "childName": CHILD_NAME}
ranking_group = dict(ranking_key, parentJson=ranking_parent,
                     child=[json.dumps(ranking, separators=(",", ":"))], childCount=1)
status, answer = call("PUT", "/jn_grouper/_doc/" + urllib.parse.quote(ccp_id(ranking_key), safe="") + "?refresh=true", ranking_group)
if status not in (200, 201):
    failures += 1
    print("falha ao gravar o resumo", status)
print("resumo da tela Curiosidades:", ranking)

print("RELATORIO maiores dominios")
for domain, recruiters in sorted(counts.items(), key=lambda pair: -pair[1])[:15]:
    print(f"{domain}\t{recruiters}")
print("OK" if failures == 0 else "FALHAS")
print("cache das entidades: 1 h")
sys.exit(0 if failures == 0 else 1)
