# Troca o cabecalho do texto do WhatsApp dos filhos ja gravados nos grupos vis_virtual_job_posting_ddd_hour do jn_grouper
# (pedido do usuario em 2026-12-18, script 204): o antigo, todo em negrito e com ponto final, vira o de
# VisJobPostingPublishingTexts.whatsAppOpening (so a primeira linha em negrito, um espaco antes do ultimo parentese).
# Cada filho e um JSON em texto; o script troca so o trecho do cabecalho no texto cru (o resto do filho fica byte a byte),
# confere que o filho ainda e um JSON cujo description comeca pelo cabecalho novo e grava com if_seq_no (a publicacao
# pode acrescentar filhos ao grupo ao mesmo tempo: em conflito, rele e tenta de novo). Sem --gravar so conta.
# Ordem: DEPOIS do deploy dos consumidores (senao o codigo antigo volta a gravar o cabecalho antigo). Idempotente.
# Uso: python -I 204-filhos-do-whatsapp-com-cabecalho-novo.py [destino] [--gravar]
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
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

PARENT = "vis_virtual_job_posting_ddd_hour"
OLD = ("*Muita vaga para olhar nesse grupo? veja s\u00f3 as que t\u00eam a ver com o seu cv "
       "(https://onias.site/meus-dados/vagas?tab=posts)\n"
       "al\u00e9m disso, enviamos seu cv para 2 mil rhs todos os dias, cadastre "
       "(https://onias.site/meus-dados/meu-curriculo).*")
NEW = ("*Muita vaga para olhar nesse grupo? veja s\u00f3 as que t\u00eam a ver com o seu cv "
       "(https://onias.site/meus-dados/vagas?tab=posts)*\n"
       "al\u00e9m disso, enviamos seu cv para 2 mil rhs todos os dias, cadastre "
       "(https://onias.site/meus-dados/meu-curriculo )")


def encodings(text):
    # o texto como fica dentro do JSON do filho: o Gson escreve "=" como \u003d; os acentos podem vir crus ou escapados
    raw = json.dumps(text, ensure_ascii=False)[1:-1]
    ascii_ = json.dumps(text)[1:-1]
    found = []
    for variant in (raw, ascii_):
        for gson in (variant.replace("=", "\\u003d"), variant):
            if gson not in found:
                found.append(gson)
    return found


OLD_VARIANTS = encodings(OLD)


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


def new_child(child):
    for old_variant in OLD_VARIANTS:
        if old_variant not in child:
            continue
        # o cabecalho novo escrito no mesmo estilo do antigo (= como \u003d ou nao, acento cru ou escapado)
        index = OLD_VARIANTS.index(old_variant)
        new_variant = encodings(NEW)[index]
        changed = child.replace(old_variant, new_variant, 1)
        parsed = json.loads(changed)
        if not parsed.get("description", "").startswith(NEW):
            raise Exception("o filho trocado nao comeca pelo cabecalho novo: " + changed[:200])
        return changed
    return child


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
        ok = status == 200 and all(not any(v in child for v in OLD_VARIANTS) for child in written["_source"]["child"])
        failures += 0 if ok else 1
        print("    gravado e conferido" if ok else "    FALHOU: %s" % put_result)
        break
print("grupos com o cabecalho antigo: %d | filhos: %d" % (groups, children))
if not write:
    print("simulacao: nada gravado (passe --gravar)")
print("OK" if failures == 0 else "FALHAS: %d" % failures)
sys.exit(1 if failures else 0)
