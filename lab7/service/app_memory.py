import os
import threading

from flask import Flask, jsonify

INSTANCE_ID = os.environ.get("INSTANCE_ID", "app-1")
PORT = int(os.environ.get("PORT", "5001"))

app = Flask(__name__)

# Счётчик в памяти процесса 
visits = 0
visits_lock = threading.Lock()


@app.get("/health")
def health():
    return jsonify(status="ok", instance_id=INSTANCE_ID)


@app.get("/process")
def process():
    return jsonify(instance_id=INSTANCE_ID)


@app.post("/visits")
def visits_increment():
    global visits
    with visits_lock:
        visits += 1
        value = visits
    return jsonify(visits=value, instance_id=INSTANCE_ID)


@app.get("/visits")
def visits_get():
    return jsonify(visits=visits, instance_id=INSTANCE_ID)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, debug=False)