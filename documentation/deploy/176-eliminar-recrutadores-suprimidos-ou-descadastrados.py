# Elimina de vis_recruiter e da gemea vis_inactive_recruiter todo recrutador cujo e-mail esta em jn_email_suppressed
# (supressoes do SendGrid: bounce, spam, invalido) ou em vis_recruiter_unsubscribed (descadastro voluntario), pedido do
# usuario em 2026-12-08. Mesmo modelo do script 125:
#   - apaga de verdade (nao move para a gemea): delete por _id direto no indice, sem os decorators;
#   - depois, os contadores do estado atual sao recalculados pelos scripts 92 (origem) e 160 (dominio); o grupo das
#     iniciais de dominio guarda o dominio mesmo depois dos deletes (regra do child por campo), entao fica como esta;
#   - antes de apagar: exige snapshot SUCCESS do jobsnow-backup das ultimas 36 h com os 2 indices e grava o _source
#     inteiro de cada registro apagado num JSONL local (fora do repositorio: tem e-mails), que permite restaurar.
# As 2 entidades de bloqueio guardam o e-mail legivel ou em SHA-1 (formato do Java): confere as duas formas.
# Sem "gravar" so conta. Idempotente: rodar de novo so encontra o que sobrou. Imprime so contagens.
# Uso: python -I 176-eliminar-recrutadores-suprimidos-ou-descadastrados.py <copia.jsonl> [gravar] [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Bloco { python -I .\176-...py <copia.jsonl> gravar }
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
#      depois: os scripts 92 e 160; o cache das entidades dura 1 h.
import datetime
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

arguments = sys.argv[1:]
copy_path = arguments[0]
write = len(arguments) > 1 and arguments[1] == "gravar"
target_url = (arguments[2] if len(arguments) > 2 else "http://127.0.0.1:9210").rstrip("/")
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
INDEXES = ("vis_recruiter", "vis_inactive_recruiter")


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def search_all(index):
    status, answer = call("POST", "/" + index + "/_pit?keep_alive=2m")
    if status == 404:
        return []
    if status != 200:
        sys.exit("falha ao abrir " + index + " " + str(status))
    pit = answer["id"]
    hits, after = [], None
    while True:
        body = {"size": 1000, "query": {"match_all": {}}, "sort": [{"_shard_doc": "asc"}],
                "pit": {"id": pit, "keep_alive": "2m"}}
        if after is not None:
            body["search_after"] = after
        status, answer = call("POST", "/_search", body)
        if status != 200:
            sys.exit("falha ao ler " + index + " " + str(status))
        page = answer["hits"]["hits"]
        if not page:
            call("DELETE", "/_pit", {"id": pit})
            return hits
        hits.extend(page)
        pit = answer.get("pit_id", pit)
        after = page[-1]["sort"]


def sha1(text):
    digest = hashlib.sha1(text.encode("utf-8")).digest()
    number = int.from_bytes(digest, "big", signed=True)
    return format(number, "x")


def recent_snapshot():
    status, answer = call("GET", "/_snapshot/jobsnow-backup/_all")
    snapshots = answer.get("snapshots", []) if status == 200 else []
    limit = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=36)).timestamp() * 1000
    recent = [s for s in snapshots if s.get("state") == "SUCCESS" and all(i in s.get("indices", []) for i in INDEXES)
              and s.get("start_time_in_millis", 0) >= limit]
    return recent[-1]["snapshot"] if recent else ""


blocks = {
    "jn_email_suppressed": {hit["_source"].get("email", "") for hit in search_all("jn_email_suppressed")},
    "vis_recruiter_unsubscribed": {hit["_source"].get("email", "") for hit in search_all("vis_recruiter_unsubscribed")},
}
print("bloqueios lidos:", {name: len(emails) for name, emails in blocks.items()})


def reasons(email):
    forms = {email, email.lower(), email.strip().lower(), sha1(email), sha1(email.strip().lower())}
    return [name for name, emails in blocks.items() if forms & emails]


targets, counts = [], {}
for index in INDEXES:
    for hit in search_all(index):
        email = hit["_source"].get("email", "")
        why = reasons(email)
        if not why:
            continue
        targets.append((index, hit["_id"], hit["_source"], why))
        for name in why:
            key = index + " por " + name
            counts[key] = counts.get(key, 0) + 1
for index in INDEXES:
    print(index, "a eliminar:", sum(1 for t in targets if t[0] == index))
print("por motivo (um registro pode ter os 2):", counts)
if not write:
    print("simulacao: nada apagado (passe 'gravar')")
    sys.exit(0)
if not targets:
    print("nada a apagar")
    sys.exit(0)

snapshot = recent_snapshot()
print("snapshot recente:", snapshot or "nenhum")
if not snapshot:
    sys.exit("sem snapshot das ultimas 36 h com vis_recruiter e vis_inactive_recruiter: nada apagado")

with open(copy_path, "a", encoding="utf-8") as copy:
    for index, doc_id, source, why in targets:
        copy.write(json.dumps({"index": index, "_id": doc_id, "reasons": why, "_source": source}, ensure_ascii=False) + "\n")
print("copia gravada antes do delete:", len(targets), "linhas")

deleted, failures = 0, 0
for start in range(0, len(targets), 1000):
    lines = [json.dumps({"delete": {"_index": index, "_id": doc_id}}) for index, doc_id, _, _ in targets[start:start + 1000]]
    body = ("\n".join(lines) + "\n").encode("utf-8")
    request = urllib.request.Request(target_url + "/_bulk", data=body, method="POST")
    request.add_header("Content-Type", "application/x-ndjson")
    if auth:
        request.add_header("Authorization", auth)
    with opener.open(request) as response:
        answer = json.loads(response.read())
    for item in answer["items"]:
        result = item["delete"]
        if result.get("result") == "deleted":
            deleted += 1
        elif result.get("status") != 404:
            failures += 1
call("POST", "/" + ",".join(INDEXES) + "/_refresh")
for index in INDEXES:
    status, answer = call("GET", "/" + index + "/_count")
    print(index, "restam:", answer.get("count"))
print("apagados:", deleted, "| falhas:", failures)
sys.exit(1 if failures else 0)
