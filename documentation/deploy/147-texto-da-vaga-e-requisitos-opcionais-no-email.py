# Texto da vaga e requisitos opcionais no e-mail dos curriculos da vaga (2026-12-02). Na tela curriculos/vagas-cadastradas,
# a vaga completa (aba Opcoes, "Opcoes de como receber curriculos aderentes desta vaga") manda ao RH os curriculos
# aderentes (instantaneo, de hora em hora, diario ou semanal). A partir de agora esse e-mail traz:
#   - logo apos a abertura, o texto da vaga ("Texto da vaga:" + a descricao, {positionDescription});
#   - em cada curriculo, no alto da coluna "Idiomas e habilidades", os requisitos opcionais da vaga (as habilidades
#     desejaveis, shouldSkills) que o curriculo tem e os que nao tem: "Requisitos opcionais encontrados: ..." e
#     "Requisitos opcionais nao encontrados: ...".
#
# Regra "igual" de jn_email_template_message e jn_system_message. Copia do ES local (semeado por
# VisEntityPositionResumes.getFirstRecordsToInsert e VisRecruiterResumesTexts.getSeeds) para o destino, com o mesmo _id:
#   - 4 templates: VisNotifyRecruiterAboutResumeOfThePosition e VisNotifyRecruiterAboutResumesOfThePosition, pt e en;
#   - 4 mensagens: VisRecruiterResumesTexts.desiredSkillsFound e desiredSkillsNotFound, pt e en.
# Aborta sem gravar nada se o local ainda nao tiver os textos novos. Idempotente. Confere o que gravou.
#
# Ordem: rode o script ANTES do deploy dos consumidores e do cron (quem envia esses e-mails); a ordem inversa poe no ar
# um codigo que busca as mensagens novas, que ainda nao existiriam (o envio falharia). O template novo com o codigo antigo
# so mostraria "Texto da vaga:" vazio ate o deploy. O cache das entidades dura 1 h: depois do deploy, reiniciar o PM2.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -X utf8 147-texto-da-vaga-e-requisitos-opcionais-no-email.py [destino] [origem]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\147-texto-da-vaga-e-requisitos-opcionais-no-email.py
#      destino padrao: tunel de producao (http://127.0.0.1:9210); origem padrao: ES local (http://127.0.0.1:9200)
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
destination = arguments[0].rstrip("/") if len(arguments) > 0 else "http://127.0.0.1:9210"
origin = arguments[1].rstrip("/") if len(arguments) > 1 else "http://127.0.0.1:9200"
auth = os.environ.get("ES_DESTINO_AUTH", "")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# (indice, _id, trecho que o registro novo tem de ter no local)
RECORDS = [
    ("jn_email_template_message", "-4dec50d7bf1144b1d41b0a09ef60ab0dd3057dd6", "{positionDescription}"),
    ("jn_email_template_message", "-59a8c31f1b7a9b35694848346470dc1bc62af9bc", "{positionDescription}"),
    ("jn_email_template_message", "4fe785b3c89c37fcaa22af5a428bdfa45bdc9ed9", "{positionDescription}"),
    ("jn_email_template_message", "1ebf56647e29075e0e921c1e1105010ba04990b", "{positionDescription}"),
    ("jn_system_message", "3db99ce7e543c949a6f75f50ac00e8d614f800e0", "VisRecruiterResumesTexts.desiredSkillsFound"),
    ("jn_system_message", "-6decc49e19caa0081c326001f77ac111cc9da857", "VisRecruiterResumesTexts.desiredSkillsFound"),
    ("jn_system_message", "7f06aca7a37b9eba729d41ab654f31497d386084", "VisRecruiterResumesTexts.desiredSkillsNotFound"),
    ("jn_system_message", "4b44ded185ff5793480b2bc759aebefec1dd129", "VisRecruiterResumesTexts.desiredSkillsNotFound"),
]


def call(url, method, path, body=None, authorization=""):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if authorization:
        request.add_header("Authorization", authorization)
    try:
        with opener.open(request, timeout=60) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def document_path(index, record_id):
    return "/%s/_doc/%s" % (index, urllib.parse.quote(record_id, safe=""))


status, cluster = call(destination, "GET", "/", authorization=auth)
print("destino:", destination, cluster.get("cluster_name"))

sources = []
for index, record_id, expected in RECORDS:
    status, answer = call(origin, "GET", document_path(index, record_id))
    source = answer.get("_source", {})
    if status != 200 or expected not in json.dumps(source, ensure_ascii=False):
        print("ABORTADO: a origem %s nao tem o registro novo %s/%s (%s)" % (origin, index, record_id, expected))
        sys.exit(1)
    sources.append((index, record_id, source))

failures = 0
for index, record_id, source in sources:
    path = document_path(index, record_id)
    status, answer = call(destination, "PUT", path + "?refresh=true", source, auth)
    reread_status, reread = call(destination, "GET", path, authorization=auth)
    ok = status in (200, 201) and reread_status == 200 and reread.get("_source") == source
    label = source.get("templateId") or source.get("systemMessageName")
    print(index, label, source.get("language"), ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
