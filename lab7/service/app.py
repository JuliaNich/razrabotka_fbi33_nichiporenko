import os
import threading

import psycopg2
from psycopg2.pool import ThreadedConnectionPool
from flask import Flask, jsonify

import logging
import time

INSTANCE_ID = os.environ.get("INSTANCE_ID", "app-1")

JOB_LOCK_KEY = 7001      # одинаковый для всех экземпляров
JOB_INTERVAL = 10        # секунд

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] " + INSTANCE_ID + ": %(message)s",
)
log = logging.getLogger("job")

PORT = int(os.environ.get("PORT", "5001"))

# Параметры БД из окружения 
DB_CONFIG = dict(
    host=os.environ.get("DB_HOST", "localhost"),
    port=int(os.environ.get("DB_PORT", "5432")),
    dbname=os.environ.get("DB_NAME", "labdb"),
    user=os.environ.get("DB_USER", "lab"),
    password=os.environ.get("DB_PASSWORD", "lab"),
)

app = Flask(__name__)
db_pool = ThreadedConnectionPool(1, 10, **DB_CONFIG)


def run_query(sql, params=None):
    """Выполняет один запрос в своей транзакции и возвращает первую строку."""
    conn = db_pool.getconn()
    try:
        with conn:                      # COMMIT при успехе, ROLLBACK при ошибке
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()
    finally:
        db_pool.putconn(conn)


@app.get("/health")
def health():
    return jsonify(status="ok", instance_id=INSTANCE_ID)


@app.get("/process")
def process():
    return jsonify(instance_id=INSTANCE_ID)


@app.post("/visits")
def visits_increment():
    # Увеличение одним атомарным SQL-запросом (RETURNING сразу отдаёт новое значение)
    row = run_query(
        "UPDATE counters SET value = value + 1 WHERE name = 'visits' RETURNING value"
    )
    if row is None:
        return jsonify(error="счётчик visits не найден"), 500
    return jsonify(visits=row[0], instance_id=INSTANCE_ID)


@app.get("/visits")
def visits_get():
    row = run_query("SELECT value FROM counters WHERE name = 'visits'")
    if row is None:
        return jsonify(error="счётчик visits не найден"), 500
    return jsonify(visits=row[0], instance_id=INSTANCE_ID)

def run_job_once():
    """Одна попытка выполнить периодическую задачу. Всё в одной транзакции."""
    conn = db_pool.getconn()
    try:
        with conn:                        
            with conn.cursor() as cur:

                cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (JOB_LOCK_KEY,))
                got_lock = cur.fetchone()[0]

                if not got_lock:
                    log.info("блокировка занята, запуск пропущен")
                    return

                slot = int(time.time()) // JOB_INTERVAL * JOB_INTERVAL
                cur.execute("SELECT 1 FROM job_runs WHERE slot = %s", (slot,))
                if cur.fetchone():
                    log.info("слот %s уже выполнен другим экземпляром, пропуск", slot)
                    return

                log.info("ВЫПОЛНЯЮ задачу, слот %s", slot)
                cur.execute(
                    "INSERT INTO job_runs (slot, instance_id) VALUES (%s, %s)",
                    (slot, INSTANCE_ID),
                )
    except Exception:
        log.exception("ошибка при выполнении задачи")
    finally:
        db_pool.putconn(conn)


def job_loop():
    """Каждые 10 секунд пытается запустить задачу."""
    while True:
        run_job_once()
        time.sleep(JOB_INTERVAL)

if __name__ == "__main__":
    threading.Thread(target=job_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)