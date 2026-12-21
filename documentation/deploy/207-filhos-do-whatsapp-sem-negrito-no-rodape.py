# Tira o negrito do rodape do texto do WhatsApp dos filhos ja gravados nos grupos vis_virtual_job_posting_ddd_hour do
# jn_grouper (pedido do usuario em 2026-12-21, script 207): o rodape ia entre asteriscos, o negrito do WhatsApp nao
# atravessa as linhas dele e o asterisco final, colado no ultimo link (https://t.me/joinchat/q_PRgF_18n00NjEx*), quebrava
# o link. O codigo (VisBusinessJobPostingPublishingMessage.getWhatsAppText, vis 67538a7) ja grava sem eles.
# Cada filho e um JSON em texto; o script tira, no texto cru, so o asterisco que abre o rodape (o ultimo
# "\n\n*Recrutador, cadastre vagas" ou "\n\n*Recruiter, register") e o que o fecha (o ultimo asterisco depois do link do
# grupo de tecnologia); o resto do filho fica byte a byte. Confere que o filho ainda e um JSON igual ao antigo salvo o
# description, e que este e o antigo sem os 2 asteriscos. Grava com if_seq_no (a publicacao pode acrescentar filhos ao
# grupo ao mesmo tempo: em conflito, rele e tenta de novo). Sem --gravar so conta.
# Ordem: DEPOIS do deploy dos consumidores (senao o codigo antigo volta a gravar os asteriscos). Idempotente.
# Uso: python -I 207-filhos-do-whatsapp-sem-negrito-no-rodape.py [destino] [--gravar]
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
write = "--gravar" in sys.argv[1:]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "") if not target_url.endswith(":9200") else ""
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PARENT = "vis_virtual_job_posting_ddd_hour"
# como ficam dentro do JSON do filho (sem acento nem "=": iguais em qualquer escape do Gson)
OPENINGS = ["\\n\\n*Recrutador, cadastre vagas", "\\n\\n*Recruiter, register"]
CLOSING = "q_PRgF_18n00NjEx*"


def call(method, path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def without_asterisks(description):
    # o mesmo corte no texto ja lido: o ultimo asterisco de abertura e o ultimo de fechamento
    for opening in ("\n\n*Recrutador, cadastre vagas", "\n\n*Recruiter, register"):
        start = description.rfind(opening)
        if start >= 0:
            break
    end = description.rfind(CLOSING)
    if start < 0 or end < 0 or end < start:
        return description
    asterisk_at_end = end + len(CLOSING) - 1
    cut = description[:asterisk_at_end] + description[asterisk_at_end + 1:]
    return cut[:start + 2] + cut[start + 3:]


def new_child(child):
    start = max(child.rfind(opening) for opening in OPENINGS)
    end = child.rfind(CLOSING)
    if start < 0 or end < 0 or end < start:
        return child
    asterisk_at_end = end + len(CLOSING) - 1
    changed = child[:asterisk_at_end] + child[asterisk_at_end + 1:]
    # o asterisco de abertura vem depois dos 2 "\n" escapados (4 caracteres)
    changed = changed[:start + 4] + changed[start + 5:]
    old, new = json.loads(child), json.loads(changed)
    expected = without_asterisks(old["description"])
    rest_old = {key: value for key, value in old.items() if key != "description"}
    rest_new = {key: value for key, value in new.items() if key != "description"}
    if new["description"] != expected or rest_old != rest_new or expected == old["description"]:
        raise Exception("troca inesperada no filho: " + changed[:200])
    return changed


def has_asterisks(child):
    return max(child.rfind(opening) for opening in OPENINGS) >= 0 and child.rfind(CLOSING) >= 0


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
query = {"size": 1000, "query": {"term": {"parentName": PARENT}}, "_source": False}
status, result = call("POST", "/jn_grouper/_search", query)
ids = [hit["_id"] for hit in result["hits"]["hits"]]
print("grupos:", len(ids))
groups, children, failures = 0, 0, 0
for group_id in ids:
    path = "/jn_grouper/_doc/" + urllib.parse.quote(group_id, safe="")
    for attempt in range(5):
        status, current = call("GET", path)
        if status == 404:
            break
        source = current["_source"]
        old_children = source.get("child", [])
        changed_children = [new_child(child) for child in old_children]
        count = sum(1 for old, new in zip(old_children, changed_children) if old != new)
        if count == 0:
            break
        groups += 1 if attempt == 0 else 0
        children += count if attempt == 0 else 0
        print("  %s %s: %d de %d filhos" % (group_id, json.dumps(source.get("parentJson")), count, len(old_children)))
        if not write:
            break
        source["child"] = changed_children
        put_path = "%s?if_seq_no=%d&if_primary_term=%d&refresh=true" % (path, current["_seq_no"], current["_primary_term"])
        put_status, put_result = call("PUT", put_path, source)
        if put_status == 409:
            continue
        status, written = call("GET", path)
        ok = status == 200 and not any(has_asterisks(child) for child in written["_source"]["child"])
        failures += 0 if ok else 1
        print("    gravado e conferido" if ok else "    FALHOU: %s" % put_result)
        break
print("grupos com o rodape em negrito: %d | filhos: %d" % (groups, children))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
