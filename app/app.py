import logging
import random
import sys
import time

from flask import Flask, jsonify
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

app = Flask(__name__)

# ---- LOGS: har line "level=... msg=..." format mein print hogi ----
logging.basicConfig(stream=sys.stdout, level=logging.INFO,
                    format="level=%(levelname)s %(message)s")
logging.getLogger("werkzeug").setLevel(logging.WARNING)  # Flask ka faltu shor band
log = logging.getLogger("order-api")

# ---- METRICS: do numbers jo Mimir mein jaayenge ----
ORDERS = Counter("orders_total", "Total orders processed", ["status"])
DURATION = Histogram("order_duration_seconds", "Time taken per order",
                     buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5])


@app.post("/order")
def create_order():
    order_id = f"ORD-{random.randint(10000, 99999)}"
    start = time.time()

    time.sleep(random.uniform(0.02, 0.15))           # normal kaam

    if random.random() < 0.10:                        # 10% orders: database slow
        time.sleep(random.uniform(1.0, 2.5))
        log.warning(f'msg="database slow" order_id={order_id}')

    if random.random() < 0.05:                        # 5% orders: payment fail
        duration = time.time() - start
        ORDERS.labels(status="failed").inc()
        DURATION.observe(duration)
        log.error(f'msg="payment failed" order_id={order_id} '
                  f'reason="gateway timeout" duration_ms={int(duration * 1000)}')
        return jsonify(order_id=order_id, status="failed"), 500

    duration = time.time() - start
    ORDERS.labels(status="success").inc()
    DURATION.observe(duration)
    log.info(f'msg="order created" order_id={order_id} duration_ms={int(duration * 1000)}')
    return jsonify(order_id=order_id, status="created"), 201


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.get("/health")
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)