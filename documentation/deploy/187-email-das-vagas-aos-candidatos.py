# E-mail mensal das vagas aos candidatos (2026-12-11): leva a producao o template (portugues e ingles) e os parametros de
# envio de VisNotifyCandidateAboutJobPostingsOfTheWeek, usados por SendJobPostingsOfTheMonthToCandidates.java (tarefa do
# Windows "JobsNow - vagas do mes aos candidatos", dia 1 de cada mes as 00:00, enviar-vagas-do-mes-aos-candidatos.ps1).
#
# O que faz, com o mesmo _id do codigo (187-sementes-email-das-vagas-aos-candidatos.jsonl, gerado por
# DumpCandidateJobPostingsEmailSeeds.java a partir do getFirstRecordsToInsert de VisEntityRecruiterResumes):
#   1. regra "igual": grava os 2 templates;
#   2. regra "adaptar": grava os parametros de envio com o sender e o moreParameters copiados dos parametros do convite
#      aos candidatos do legado (VisInviteLegacyCandidate) do proprio destino (enderecos de producao).
# Idempotente. Confere o que gravou. Nao depende de deploy: so o executor local le estes registros. Cache de 1 h nao se
# aplica (o executor e um processo novo a cada execucao).
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -I 187-email-das-vagas-aos-candidatos.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\187-email-das-vagas-aos-candidatos.py
#      (sem destino: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
auth = os.environ.get("ES_DESTINO_AUTH", "")
here = os.path.dirname(os.path.abspath(__file__))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

SEEDS_FILE = os.path.join(here, "187-sementes-email-das-vagas-aos-candidatos.jsonl")
INVITATION = "com.vis.messages.VisMessages$VisInviteLegacyCandidate"


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(target_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def get(index, record_id):
    status, answer = call("GET", "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe="")))
    return answer.get("_source") if status == 200 else None


def put(index, record_id, source):
    status, answer = call("PUT", "/%s/_doc/%s?refresh=true" % (index, urllib.parse.quote(record_id, safe="")), source)
    return status in (200, 201), answer


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
with open(SEEDS_FILE, encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]

status, found = call("POST", "/jn_email_parameters_to_send/_search", {"size": 100, "query": {"match_all": {}}})
invitation = [hit["_source"] for hit in found["hits"]["hits"] if hit["_source"].get("templateId") == INVITATION]
if len(invitation) != 1:
    print("parametros do convite: esperado 1, achados", len(invitation), "- nada gravado")
    sys.exit(1)
invitation = invitation[0]

failures = 0
for seed in seeds:
    index, record_id, source = seed["index"], seed["id"], seed["source"]
    label = "%s %s" % (index, source.get("language", "parametros"))
    if index == "jn_email_parameters_to_send":
        more = dict(source.get("moreParameters", {}))
        more.update(invitation.get("moreParameters", {}))
        source = dict(source, sender=invitation["sender"], moreParameters=more)
    ok, answer = put(index, record_id, source)
    reread = get(index, record_id)
    ok = ok and reread == source
    print(label, ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
