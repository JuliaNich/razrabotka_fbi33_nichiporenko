import itertools
import threading
import time
import os

import requests
from flask import Flask, Response, jsonify, request

app = Flask(__name__)

def parse_pool():
    raw = os.environ.get("INSTANCES", "localhost:5001,localhost:5002,localhost:5003")
    result = []
    for item in raw.split(","):
        host, port = item.strip().rsplit(":", 1)
        result.append({"host": host, "port": int(port), "alive": True})
    return result


pool = parse_pool()
pool_lock = threading.Lock()


rr_counter = 0

HEALTH_INTERVAL = 5   # секунд между проверками
HEALTH_TIMEOUT = 1    # таймаут одной проверки


def health_loop():

    while True:
        with pool_lock:
            snapshot = [(i["host"], i["port"]) for i in pool]

        for host, port in snapshot:
            try:
                r = requests.get(f"http://{host}:{port}/health", timeout=HEALTH_TIMEOUT)
                ok = r.status_code == 200
            except requests.RequestException:
                ok = False

            with pool_lock:
                for inst in pool:
                    if inst["host"] == host and inst["port"] == port:
                        if inst["alive"] != ok:
                            print(f"[health] {host}:{port} -> {'UP' if ok else 'DOWN'}", flush=True)
                        inst["alive"] = ok

        time.sleep(HEALTH_INTERVAL)


def pick_instance():

    global rr_counter
    with pool_lock:
        active = [i for i in pool if i["alive"]]
        if not active:
            return None
        inst = active[rr_counter % len(active)]
        rr_counter += 1
        return inst["host"], inst["port"]


# Управление пулом

@app.get("/instances")
def instances_list():
    with pool_lock:
        return jsonify([
            {"host": i["host"], "port": i["port"],
             "state": "доступен" if i["alive"] else "недоступен"}
            for i in pool
        ])


@app.post("/instances")
def instances_add():
    data = request.get_json(silent=True) or {}
    host, port = data.get("host"), data.get("port")
    if not host or port is None:
        return jsonify(error="нужны поля host и port"), 400
    port = int(port)
    with pool_lock:
        if any(i["host"] == host and i["port"] == port for i in pool):
            return jsonify(error="экземпляр уже в пуле"), 409
        # Новый экземпляр считается недоступным, пока не пройдёт проверка
        pool.append({"host": host, "port": port, "alive": False})
    return jsonify(status="добавлен", host=host, port=port), 201


@app.delete("/instances/<host>:<int:port>")
def instances_delete(host, port):
    with pool_lock:
        for i in pool:
            if i["host"] == host and i["port"] == port:
                pool.remove(i)
                return jsonify(status="удалён", host=host, port=port)
    return jsonify(error="экземпляр не найден"), 404


# Проксирование всех остальных запросов 

@app.route("/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/<path:path>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def proxy(path):
    target = pick_instance()
    if target is None:
        return jsonify(error="нет доступных экземпляров"), 503
    host, port = target
    url = f"http://{host}:{port}/{path}"
    try:
        r = requests.request(
            method=request.method,
            url=url,
            params=request.args,
            data=request.get_data(),
            headers={k: v for k, v in request.headers if k.lower() != "host"},
            timeout=5,
        )
    except requests.RequestException:
        return jsonify(error=f"экземпляр {host}:{port} не ответил"), 502
    return Response(r.content, status=r.status_code,
                    content_type=r.headers.get("Content-Type"))


if __name__ == "__main__":
    threading.Thread(target=health_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=8000, debug=False, threaded=True)