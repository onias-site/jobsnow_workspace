# Publicacao diaria das vagas nos grupos (jobsnow-publicacao-das-vagas, 10:00, VisBusinessPositionPublishingMessage),
# 2026-12-02. A mensagem de cada vaga passa a trazer:
#   - a descricao da vaga, depois dos contatos ("<b>Descricao da vaga:</b>" + o texto); longa demais, vai numa mensagem
#     propria, respondendo a anterior, cortada no limite de 4096 sem quebrar o html;
#   - as regioes pelos nomes ("Regioes: Home office, Sao Paulo - SP, ...") em vez dos numeros dos ddds ("Regioes (DDD):
#     Home office, 11, ..."); todas marcadas viram "Aceita home office ou qualquer lugar do pais" (ou "Qualquer lugar do
#     pais", sem o home office).
#
# Regra "igual" de jn_system_message. Copia do ES local (semeado por VisRecruiterResumesTexts.getSeeds) para o destino,
# com o mesmo _id: positionPublishingRegions (alterada), positionPublishingAnyRegion, positionPublishingAnyRegionOnSite e
# positionPublishingDescription (novas), pt e en. Aborta sem gravar nada se o local ainda nao tiver os textos novos.
# Idempotente. Confere o que gravou.
#
# Ordem: rode o script ANTES de `/ccp-deploy cron` (o job das 10:00 roda no processo diario); o codigo novo sem as
# mensagens falharia na publicacao. Com o codigo antigo, so a linha "Regioes:" perde o "(DDD)" ate o deploy. O cache
# das entidades dura 1 h.
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -X utf8 148-descricao-e-regioes-na-publicacao-das-vagas.py [destino] [origem]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\148-descricao-e-regioes-na-publicacao-das-vagas.py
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
    ("jn_system_message", "35fa0ba1af1ab0dbac06331dd1850f7591915ef7", "Regiões: {value}"),
    ("jn_system_message", "-6094475a0ddd5095f2a9610e8235cc25cf93546f", "\"Regions: {value}\""),
    ("jn_system_message", "515f58c5fa77579237d52c360413f361543630ad", "VisRecruiterResumesTexts.positionPublishingAnyRegion\""),
    ("jn_system_message", "480e61e077fd572f8bb8d969723b685eb2bce7c", "VisRecruiterResumesTexts.positionPublishingAnyRegion\""),
    ("jn_system_message", "77bde19826f106e5828e3580993db986cd4d31c1", "VisRecruiterResumesTexts.positionPublishingAnyRegionOnSite"),
    ("jn_system_message", "-20c426aacc9a43cc6a7f46b0bffcb2eeaf19c00c", "VisRecruiterResumesTexts.positionPublishingAnyRegionOnSite"),
    ("jn_system_message", "-4b6e16c83d77e44bfa3194a1de46193d4eb4ca5d", "VisRecruiterResumesTexts.positionPublishingDescription"),
    ("jn_system_message", "-4ba5a9e4ddb1fab1c4895975043860a5a8e66b49", "VisRecruiterResumesTexts.positionPublishingDescription"),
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
