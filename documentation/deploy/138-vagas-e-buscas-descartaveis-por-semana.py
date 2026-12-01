# Vagas do /salvarVaga e buscas de curriculos descartaveis por semana (2026-11-30): vis_job_posting, vis_resume_filter e
# vis_resume_filter_description passam de @CcpEntityDisposable(daily) para weekly. O periodo do id deixa de ser o dia
# (ddMMyyyy) e passa a ser o ano da semana e o numero dela (YYYYww, semana de domingo a sabado, regra brasileira); o
# registro dura 7 dias depois do ultimo save, nao mais 24 horas.
#
# A fonte de cada registro vivo e a sua copia em jn_disposable_record, que guarda a chave (id), o momento da gravacao
# (trueTimestamp) e o registro (json). Para cada copia de uma das 3 entidades ainda no formato do dia:
#   1. o documento da semana: SHA-1 de "<YYYYww da gravacao>, <id da entidade>" (JnDisposableEntity.calculateId), com o
#      _source do documento do dia quando ele ainda existe, senao o json da copia (so os campos do mapeamento);
#   2. a copia: format YYYYww, timestamp = trueTimestamp + 7 dias, date idem;
#   3. o grupo de expurgo da copia no jn_grouper (parent jn_virtual_disposable_record_to_purge, child
#      jn_disposable_record) passa a ter so o documento da semana, com timestamp = fim da semana (domingo 00:00);
#   4. os documentos do dia que o grupo listava sao apagados.
# Uma copia que, com 7 dias, ainda assim ja expirou nao volta: so sai a copia, o grupo e os documentos dela.
# Registros cuja copia ja foi expurgada (gravados ha mais de 24 horas e ja expurgados) nao tem como voltar.
# No fim, documento das 3 entidades que nao e de nenhuma copia viva so e contado, nunca apagado (o expurgo de hora em hora
# cuida do que estiver no grupo de alguma copia).
# Os filhos de vis_virtual_job_posting_hour nao mudam: a publicacao de hora em hora le a vaga pela chave, nao pelo id
# do documento.
# Idempotente: copia ja no formato YYYYww e so conferida.
#
# Ordem: DEPOIS do deploy da vis, dos consumidores e do cron. Entre o deploy e o script, o codigo novo procura o id da
# semana, nao acha, e responde pela copia (ainda valida por 24 horas): nada se perde. Depois, publicar nova revisao das
# APIs e reiniciar o PM2, ou esperar 1 hora (cache das copias). Rodar de novo depois nao estraga nada.
#
# Uso: ES_DESTINO_AUTH=<valor do Authorization> python 138-vagas-e-buscas-descartaveis-por-semana.py [url do destino]
#      (sem url: o tunel de producao, http://127.0.0.1:9210; para o ES local, http://localhost:9200)
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

target = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:9210"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# os campos da chave de cada entidade (@CcpEntityFieldPrimaryKey), em ordem alfabetica, como CcpEntity.calculateId
PRIMARY_KEYS = {"vis_job_posting": ["postId"], "vis_resume_filter": ["id"],
                "vis_resume_filter_description": ["email", "filterId"]}
ENTITIES = list(PRIMARY_KEYS)
OLD_FORMAT = "ddMMyyyy"
NEW_FORMAT = "YYYYww"
SEVEN_DAYS = 7 * 86_400_000
BRT = datetime.timezone(datetime.timedelta(hours=-3))
PARENT_NAME = "jn_virtual_disposable_record_to_purge"
COPY_NAME = "jn_disposable_record"


def java_hash(text):
    # CcpHashDecorator.asString: BigInteger com sinal em base 16, nunca hexdigest
    return format(int.from_bytes(hashlib.sha1(text.encode("utf-8")).digest(), "big", signed=True), "x")


def ugly(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def start_of_the_week(day):
    # domingo da semana do dia
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def week_of(millis):
    # YYYYww pela regra brasileira (pt-BR): semana de domingo a sabado, a semana 1 e a do dia 1 de janeiro
    day = datetime.datetime.fromtimestamp(millis / 1000, BRT).date()
    sunday = start_of_the_week(day)
    week_year = (sunday + datetime.timedelta(days=6)).year
    first_sunday = start_of_the_week(datetime.date(week_year, 1, 1))
    number = (sunday - first_sunday).days // 7 + 1
    end = datetime.datetime.combine(sunday + datetime.timedelta(days=7), datetime.time(0, 0), BRT)
    return "%d%02d" % (week_year, number), int(end.timestamp() * 1000)


def entity_id(primary_key):
    # CcpEntity.calculateId: SHA-1 dos valores da chave ordenados pelo nome do campo, juntos com ", "
    values = []
    for name in sorted(primary_key):
        value = primary_key[name]
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        values.append(str(value))
    return java_hash(", ".join(values))


def date_text(millis):
    moment = datetime.datetime.fromtimestamp(millis / 1000, BRT)
    return moment.strftime("%d/%m/%Y %H:%M:%S.") + "%03d" % (millis % 1000)


def call(method, path, body=None, ndjson=None):
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode()
    if ndjson is not None:
        data = ("\n".join(ugly(line) for line in ndjson) + "\n").encode("utf-8")
        headers["Content-Type"] = "application/x-ndjson"
    request = urllib.request.Request(target + path, data=data, method=method, headers=headers)
    auth = os.environ.get("ES_DESTINO_AUTH", "")
    if auth:
        request.add_header("Authorization", auth)
    try:
        with opener.open(request) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}")


def read_all(index, query):
    status, answer = call("POST", "/" + index + "/_search?scroll=1m", {"size": 1000, "query": query})
    if status != 200:
        print("leitura de", index, "falhou", status, answer)
        sys.exit(1)
    hits = []
    while answer["hits"]["hits"]:
        hits += answer["hits"]["hits"]
        status, answer = call("POST", "/_search/scroll", {"scroll": "1m", "scroll_id": answer["_scroll_id"]})
    return hits


def mget(index, ids):
    found = {}
    for start in range(0, len(ids), 1000):
        status, answer = call("POST", "/" + index + "/_mget", {"ids": ids[start:start + 1000]})
        if status != 200:
            print("mget de", index, "falhou", status, answer)
            sys.exit(1)
        for document in answer["docs"]:
            if document.get("found"):
                found[document["_id"]] = document["_source"]
    return found


def bulk(lines):
    for start in range(0, len(lines), 1000):
        status, answer = call("POST", "/_bulk?refresh=true", ndjson=lines[start:start + 1000])
        errors = [item for item in answer.get("items", []) if list(item.values())[0].get("error")]
        if status != 200 or errors:
            print("bulk falhou", status, errors[:5])
            sys.exit(1)


def mapped_fields(index):
    status, answer = call("GET", "/" + index + "/_mapping")
    if status != 200:
        print("mapeamento de", index, "falhou", status, answer)
        sys.exit(1)
    return set(list(answer.values())[0]["mappings"].get("properties", {}).keys())


def group_id(copy_id):
    return java_hash(COPY_NAME + ", " + copy_id + ", " + PARENT_NAME)


now = int(time.time() * 1000)
failures = 0
for index in ENTITIES:
    fields = mapped_fields(index)
    # os documentos antes das copias: um registro gravado durante o script tem a copia lida, nunca vira sobra
    documents = {hit["_id"]: hit["_source"] for hit in read_all(index, {"match_all": {}})}
    copies = read_all(COPY_NAME, {"term": {"entity": index}})
    groups = mget("jn_grouper", [group_id(copy["_id"]) for copy in copies])
    lines = []
    live_ids = set()
    migrated_ids = set()
    migrated = expired = already = 0
    for copy in copies:
        copy_id = copy["_id"]
        source = copy["_source"]
        # a chave vem do registro guardado na copia: em vis_resume_filter (chave "id") ja se viu copia com o campo id da
        # raiz igual ao id do registro em vez da chave em JSON; o _id da copia estava certo, e o script regrava o campo
        primary_key = {name: source["json"][name] for name in PRIMARY_KEYS[index]}
        base_id = entity_id(primary_key)
        if java_hash(index + ", " + ugly(primary_key)) != copy_id:
            print("  copia", copy_id, "nao confere com a chave", ugly(primary_key), "- nao migrada")
            failures += 1
            continue
        written_at = int(source["trueTimestamp"])
        week, end_of_the_week = week_of(written_at)
        new_id = java_hash(week + ", " + base_id)
        group = groups.get(group_id(copy_id))
        old_children = [json.loads(child) for child in (group or {}).get("child", [])]
        old_ids = [child["id"] for child in old_children if child.get("entity") == index and child["id"] != new_id]

        if source.get("format") == NEW_FORMAT:
            already += 1
            live_ids.add(new_id)
            live_ids.update(child["id"] for child in old_children if child.get("entity") == index)
            continue

        expiration = written_at + SEVEN_DAYS
        if expiration <= now:
            lines += [{"delete": {"_index": COPY_NAME, "_id": copy_id}}]
            if group:
                lines += [{"delete": {"_index": "jn_grouper", "_id": group_id(copy_id)}}]
            lines += [{"delete": {"_index": index, "_id": old_id}} for old_id in old_ids]
            expired += 1
            continue

        old_day = datetime.datetime.fromtimestamp(written_at / 1000, BRT).strftime("%d%m%Y")
        day_document = documents.get(java_hash(old_day + ", " + base_id))
        record = day_document if day_document is not None else {k: v for k, v in source["json"].items() if k in fields}
        child = ugly({"entity": index, "id": new_id, "timestamp": end_of_the_week})
        new_copy = dict(source, id=ugly(primary_key), format=NEW_FORMAT, timestamp=expiration, date=date_text(expiration))
        new_group = {"parentId": copy_id, "parentName": PARENT_NAME, "childName": COPY_NAME,
                     "parentJson": {"entity": index, "id": ugly(primary_key)}, "child": [child], "childCount": 1}
        if group:
            new_group = dict(group, child=[child], childCount=1)
        lines += [{"index": {"_index": index, "_id": new_id}}, record,
                  {"index": {"_index": COPY_NAME, "_id": copy_id}}, new_copy,
                  {"index": {"_index": "jn_grouper", "_id": group_id(copy_id)}}, new_group]
        lines += [{"delete": {"_index": index, "_id": old_id}} for old_id in old_ids]
        live_ids.add(new_id)
        migrated_ids.add(new_id)
        migrated += 1

    if lines:
        bulk(lines)

    remaining_copies = read_all(COPY_NAME, {"term": {"entity": index}})
    old_format = [copy for copy in remaining_copies if copy["_source"].get("format") != NEW_FORMAT]
    remaining_documents = {hit["_id"] for hit in read_all(index, {"match_all": {}})}
    missing = migrated_ids - remaining_documents
    without_copy = remaining_documents - live_ids
    print(index, "| copias:", len(copies), "| migradas:", migrated, "| ja na semana:", already,
          "| expiradas e apagadas:", expired, "| documentos agora:", len(remaining_documents),
          "| documentos sem copia viva (so contados):", len(without_copy))
    if old_format or missing:
        print("  PENDENCIA: copias no formato antigo:", len(old_format), "| documentos migrados faltando:", len(missing))
        failures += 1

if failures:
    sys.exit(1)
