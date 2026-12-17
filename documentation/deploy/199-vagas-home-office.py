# Poe ddd = [10] nas vagas home office ja gravadas (2026-12-17) e escreve em jsonl os registros (com o id), que o
# LoadHomeOfficeJobPostings.java poe no grupo do ddd 10. Os ids vem de um arquivo, um por linha, com a classificacao feita
# lendo cada vaga; a atualizacao e parcial (nunca pela entidade, que refaria a busca de curriculos e os e-mails).
# Chamado pelo 199-vagas-home-office.ps1. Uso: python -I 199-vagas-home-office.py <destino> <ids.txt> <saida.jsonl> [--gravar]
import json
import os
import sys
import urllib.request

target_url, ids_file, output_file = sys.argv[1].rstrip("/"), sys.argv[2], sys.argv[3]
write = "--gravar" in sys.argv[4:]
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, text, content_type="application/json"):
    request = urllib.request.Request(target_url + path, data=text.encode("utf-8"), method=method)
    request.add_header("Content-Type", content_type)
    if auth:
        request.add_header("Authorization", auth)
    with opener.open(request, timeout=300) as response:
        return json.loads(response.read())


def read(ids):
    return call("POST", "/vis_job_posting/_mget", json.dumps({"ids": ids}))["docs"]


with open(ids_file, encoding="utf-8") as source:
    ids = list(dict.fromkeys(line.strip() for line in source if line.strip()))
docs = [doc for doc in read(ids) if doc.get("found")]
pending = [doc for doc in docs if doc["_source"].get("ddd") != [10]]
print("ids %d, encontradas %d, sem ddd [10]: %d" % (len(ids), len(docs), len(pending)))
failures = 0
if write and pending:
    lines = []
    for doc in pending:
        lines.append(json.dumps({"update": {"_index": "vis_job_posting", "_id": doc["_id"]}}))
        lines.append(json.dumps({"doc": {"ddd": [10]}}))
    answer = call("POST", "/_bulk?refresh=true", "\n".join(lines) + "\n", "application/x-ndjson")
    failures = sum(1 for item in answer["items"] if item["update"]["status"] >= 300)
    docs = [doc for doc in read(ids) if doc.get("found")]
    print("com ddd [10] agora: %d, falhas %d" % (sum(1 for doc in docs if doc["_source"].get("ddd") == [10]), failures))
with open(output_file, "w", encoding="utf-8", newline="\n") as output:
    for doc in docs:
        output.write(json.dumps(dict(doc["_source"], ddd=[10], id=doc["_id"]), ensure_ascii=False) + "\n")
sys.exit(1 if failures else 0)
