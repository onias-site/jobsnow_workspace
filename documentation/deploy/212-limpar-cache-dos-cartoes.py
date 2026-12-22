# Tira do cache de producao (Memorystore, 1 h por registro) so os registros gravados por
# 212-cartoes-dos-curriculos-nos-emails.py: com o modelo antigo em cache, o codigo novo mandaria os cartoes sem estilo.
# O cache se refaz do Elasticsearch na leitura seguinte. Abre um tunel pela VM ate o Memorystore (porta local 6380), le o
# endereco de C:\segredos\producao.json (sem mostra-lo) e fecha o tunel no fim.
# Rode logo depois do 212 --gravar e antes do deploy. Sem --limpar so conta quantos estao em cache. Idempotente.
# Uso: python -I .\212-limpar-cache-dos-cartoes.py [--limpar]
import json
import os
import socket
import subprocess
import sys
import time

LOCAL_PORT = 6380
here = os.path.dirname(os.path.abspath(__file__))
command = "DEL" if "--limpar" in sys.argv[1:] else "EXISTS"
with open(r"C:\segredos\producao.json", encoding="utf-8-sig") as properties_file:
    properties = json.load(properties_file)
target = "%s:%s" % (properties["memorystore.host"], properties["memorystore.port"])
with open(os.path.join(here, "212-sementes-cartoes-dos-curriculos.jsonl"), encoding="utf-8") as seeds_file:
    seeds = [json.loads(line) for line in seeds_file if line.strip()]
keys = ["records.entity.%s.id.%s" % (seed["index"], seed["id"]) for seed in seeds]


def ask(*words):
    parts = [word.encode("utf-8") for word in words]
    message = b"*%d\r\n" % len(parts) + b"".join(b"$%d\r\n%s\r\n" % (len(part), part) for part in parts)
    with socket.create_connection(("127.0.0.1", LOCAL_PORT), timeout=20) as connection:
        connection.sendall(message)
        return connection.makefile("rb").readline().decode("utf-8").strip()


gcloud = os.path.join(os.environ["LOCALAPPDATA"], "Google", "Cloud SDK", "google-cloud-sdk", "bin", "gcloud.cmd")
tunnel = subprocess.Popen([gcloud, "compute", "ssh", "jobsnow-vm", "--project=jobsnow-prd", "--zone=southamerica-east1-a",
                           "--tunnel-through-iap", "--quiet", "--", "-L", "%d:%s" % (LOCAL_PORT, target), "-N"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    answer = ""
    for attempt in range(45):
        time.sleep(2)
        try:
            answer = ask("PING")
        except OSError:
            continue
        if answer:
            break
    if answer != "+PONG":
        print("ABORTADO: o cache nao respondeu pelo tunel")
        sys.exit(1)
    # uma chave por vez: varias numa chamada falhariam entre slots com o cluster mode ligado
    answers = [ask(command, key) for key in keys]
    wrong = [answer for answer in answers if answer not in (":0", ":1")]
    print("registros: %d | %s: %d | respostas inesperadas: %d"
          % (len(keys), "retirados do cache" if command == "DEL" else "em cache", answers.count(":1"), len(wrong)))
    sys.exit(1 if wrong else 0)
finally:
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(tunnel.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
