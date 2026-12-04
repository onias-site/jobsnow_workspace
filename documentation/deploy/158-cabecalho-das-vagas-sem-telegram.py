# Cabecalho das vagas do /salvarVaga (2026-12-04, depois do script 156): a frase aos candidatos que abre cada vaga
# publicada nos grupos de tecnologia pelo user bot (VisJobPostingPublishingTexts.candidates, jn_system_message) ganha,
# ao final, a linha "Se nao tens telegram, veja as vagas aderentes ao teu perfil aqui" (e o equivalente em ingles), com
# o link da aba Posts do site, https://onias.site/meus-dados/vagas?tab=posts.
#
# Regra "igual": grava os 2 registros (portugues e ingles) com o mesmo _id do codigo (o dos scripts 130, 135, 141 e 156).
# Idempotente. Confere o que gravou. Nao depende de deploy: vale para a proxima publicacao depois do cache das
# entidades (1 h; reiniciar os consumidores resolve antes).
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python -I 158-cabecalho-das-vagas-sem-telegram.py [destino]
#      ou: & .\com-tunel-de-producao.ps1 -Script .\158-cabecalho-das-vagas-sem-telegram.py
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
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

NAME = "com.vis.business.job.posting.VisJobPostingPublishingTexts.candidates"
LINK = "<a href=\"https://t.me/onias_site_user_prd_bot\">"
POSTS = "<a href=\"https://onias.site/meus-dados/vagas?tab=posts\">"
RECORDS = [
    ("-10db59809765d123e6d1ac741285513d1688307", "portuguese",
     "<b>Já pensou receber vagas no teu celular de imediato? Quer que enviemos o seu currículo a 2 mil rhs? "
     "Tudo grátis, só " + LINK + "falar comigo</a>\n"
     "Se não tens telegram, veja as vagas aderentes ao teu perfil " + POSTS + "aqui</a></b>"),
    ("-68d5b5adc44d7902296d0768417c2c4ca8ef76ea", "english",
     "<b>Have you ever thought of receiving job postings on your phone right away? Do you want us to send your resume "
     "to 2 thousand HR professionals? All free, just " + LINK + "talk to me</a>\n"
     "If you don't have Telegram, see the job postings that fit your profile " + POSTS + "here</a></b>"),
]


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


status, cluster = call("GET", "/")
print("cluster:", cluster.get("cluster_name"))
failures = 0
for record_id, language, message in RECORDS:
    source = {"systemMessageName": NAME, "language": language, "message": [message]}
    path = "/jn_system_message/_doc/" + urllib.parse.quote(record_id, safe="")
    status, answer = call("PUT", path + "?refresh=true", source)
    reread_status, reread = call("GET", path)
    ok = status in (200, 201) and reread_status == 200 and reread.get("_source") == source
    print("candidates", language, ": gravado e conferido" if ok else ": FALHA " + json.dumps(answer)[:300])
    failures += 0 if ok else 1

print("falhas:", failures)
sys.exit(1 if failures else 0)
