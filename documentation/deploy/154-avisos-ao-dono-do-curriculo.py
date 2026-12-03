# Avisos ao dono do curriculo (2026-12-03): pelo bot user, o dono do curriculo (com chat em jn_instant_messenger_user)
# passa a receber
#   - a vaga do vis_job_posting que achou o seu curriculo (texto completo e horario da postagem), VisNewJobPostingForYourResume;
#   - o aviso de que o seu curriculo foi enviado a um recrutador (dominio, ou freelancer), VisYourResumeWasSentToARecruiter,
#     a cada e-mail de curriculos (diario, das vagas e do /salvarVaga).
# Este script leva a producao, com o mesmo _id do local, os registros que o seed de VisEntityResumeMessage gravou no local:
#   1. jn_instant_messenger_template_message (regra "igual"): os 2 templates, portugues e ingles ({message});
#   2. jn_instant_messenger_parameters_to_send (regra "adaptar"): os 2 parametros do bot user; chatId e moreParameters
#      que ja existirem no destino sao mantidos;
#   3. jn_system_message (regra "igual"): os 6 textos de VisResumeOwnerNoticeMessages.
# Nenhum campo nem indice novo: vis_resume_message.message ja e "text" (o limite de 500 para 5.500 caracteres e so do
# validador do java), e messageType e "keyword".
# Roda ANTES do deploy dos consumidores e do processo diario (sem os registros, a mensagem ao dono falha e vira aviso).
# O local precisa ter os seeds: rode antes o ResumeOwnerNoticesTest (que regrava os seeds) ou recrie as entidades.
# Idempotente. Depois, cache de 1 hora: reiniciar os consumidores do PM2 ou esperar.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 154-avisos-ao-dono-do-curriculo.py [destino] [origem]
#      ou: powershell -File com-tunel-de-producao.ps1 -Script 154-avisos-ao-dono-do-curriculo.py
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
target_url = arguments[0].rstrip("/") if arguments else "http://127.0.0.1:9210"
origin_url = arguments[1].rstrip("/") if len(arguments) > 1 else "http://127.0.0.1:9200"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

TEMPLATE_IDS = [
    "com.vis.messages.VisMessages$VisNewJobPostingForYourResume",
    "com.vis.messages.VisMessages$VisYourResumeWasSentToARecruiter",
]
SYSTEM_MESSAGE_PREFIX = "com.vis.business.resume.VisResumeOwnerNoticeMessages."
EXPECTED = {
    "jn_instant_messenger_template_message": 4,
    "jn_instant_messenger_parameters_to_send": 2,
    "jn_system_message": 6,
}
# campos de ambiente da regra "adaptar"
ENVIRONMENT_FIELDS = {"jn_instant_messenger_parameters_to_send": ["chatId", "moreParameters"]}


def call(base_url, method, path, body=None, authorization=""):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(base_url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if authorization:
        request.add_header("Authorization", authorization)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def target(method, path, body=None):
    return call(target_url, method, path, body, auth)


def read_origin(index, query):
    status, answer = call(origin_url, "POST", "/%s/_search" % index, {"size": 50, "query": query})
    return [(hit["_id"], hit["_source"]) for hit in answer.get("hits", {}).get("hits", [])]


status, cluster = target("GET", "/")
print("destino:", target_url, cluster.get("cluster_name"))
templates_query = {"terms": {"templateId": TEMPLATE_IDS}}
records = {
    "jn_instant_messenger_template_message": read_origin("jn_instant_messenger_template_message", templates_query),
    "jn_instant_messenger_parameters_to_send": read_origin("jn_instant_messenger_parameters_to_send", templates_query),
    "jn_system_message": read_origin("jn_system_message", {"prefix": {"systemMessageName": SYSTEM_MESSAGE_PREFIX}}),
}
failures = 0
for index, expected in EXPECTED.items():
    found = len(records[index])
    if found != expected:
        print("ORIGEM %s: %d registros, esperados %d (os seeds estao no local?)" % (index, found, expected))
        sys.exit(1)

for index, index_records in records.items():
    for record_id, source in index_records:
        path = "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))
        source = dict(source)
        status, current = target("GET", path)
        kept = []
        for field in ENVIRONMENT_FIELDS.get(index, []):
            if status == 200 and field in current.get("_source", {}):
                source[field] = current["_source"][field]
                kept.append(field)
        status, answer = target("PUT", path + "?refresh=true", source)
        status, written = target("GET", path)
        ok = status == 200 and written.get("_source") == source
        failures += 0 if ok else 1
        print("%-42s %-42s %s%s" % (index, record_id[:42], "ok" if ok else "FALHOU %s" % answer,
                                    " (mantidos: %s)" % ",".join(kept) if kept else ""))
print("registros: %d, falhas: %d" % (sum(len(index_records) for index_records in records.values()), failures))
sys.exit(1 if failures else 0)
