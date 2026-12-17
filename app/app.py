import logging
import random
import sys
import time

from flask import Flask, jsonify
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

# ---- TRACES (naya) ----
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status, StatusCode

provider = TracerProvider(resource=Resource.create({"service.name": "order-api"}))
provider.add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint="http://alloy:4318/v1/traces"))
)
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("order-api")

app = Flask(__name__)
FlaskInstrumentor().instrument_app(app)   # har request ka trace apne aap shuru

# ---- LOGS ----
logging.basicConfig(stream=sys.stdout, level=logging.INFO,
                    format="level=%(levelname)s %(message)s")
logging.getLogger("werkzeug").setLevel(logging.WARNING)
log = logging.getLogger("order-api")

# ---- METRICS ----
ORDERS = Counter("orders_total", "Total orders processed", ["status"])
DURATION = Histogram("order_duration_seconds", "Time taken per order",
                     buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5])


def current_trace_id():
    """Is request ka trace ID (log mein daalne ke liye)."""
    return format(trace.get_current_span().get_span_context().trace_id, "032x")


@app.post("/order")
def create_order():
    order_id = f"ORD-{random.randint(10000, 99999)}"
    start = time.time()
    trace_id = current_trace_id()

    with tracer.start_as_current_span("validate_order") as span:
        span.set_attribute("order.id", order_id)
        time.sleep(random.uniform(0.005, 0.02))

    with tracer.start_as_current_span("db.save_order") as span:
        time.sleep(random.uniform(0.02, 0.1))
        if random.random() < 0.10:                      # 10%: database slow
            span.set_attribute("db.slow", True)
            time.sleep(random.uniform(1.0, 2.5))
            log.warning(f'msg="database slow" order_id={order_id} trace_id={trace_id}')

    with tracer.start_as_current_span("payment.charge") as span:
        time.sleep(random.uniform(0.02, 0.06))
        if random.random() < 0.05:                      # 5%: payment fail
            span.set_status(Status(StatusCode.ERROR, "gateway timeout"))
            duration = time.time() - start
            ORDERS.labels(status="failed").inc()
            DURATION.observe(duration)
            log.error(f'msg="payment failed" order_id={order_id} reason="gateway timeout" '
                      f'duration_ms={int(duration * 1000)} trace_id={trace_id}')
            return jsonify(order_id=order_id, status="failed"), 500

    duration = time.time() - start
    ORDERS.labels(status="success").inc()
    DURATION.observe(duration)
    log.info(f'msg="order created" order_id={order_id} '
             f'duration_ms={int(duration * 1000)} trace_id={trace_id}')
    return jsonify(order_id=order_id, status="created"), 201


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.get("/health")
def health():
    return "ok"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)