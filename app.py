from __future__ import annotations
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List

import requests
from flask import Flask, jsonify, render_template

from config import SERVICES, TIMEOUT_SECONDS

app = Flask(__name__)

# Allow concurrent checks
EXECUTOR = ThreadPoolExecutor(max_workers=10)


def check_component(name: str, url: str) -> Dict:
    """Ping a component and return health info."""
    started = time.time()
    try:
        resp = requests.get(url, timeout=TIMEOUT_SECONDS)
        latency_ms = int((time.time() - started) * 1000)
        ok = resp.status_code == 200
        detail = None

        # Optional: parse JSON payload for custom health field
        try:
            js = resp.json()
            if isinstance(js, dict):
                status_field = js.get("status") or js.get("state") or js.get("health")
                if isinstance(status_field, str):
                    ok = ok and status_field.lower() in {"up", "ok", "healthy", "ready"}
                detail = js.get("message") or js.get("detail")
        except Exception:
            pass

        return {
            "name": name,
            "url": url,
            "ok": ok,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "detail": detail,
        }

    except requests.RequestException as e:
        latency_ms = int((time.time() - started) * 1000)
        return {
            "name": name,
            "url": url,
            "ok": False,
            "status_code": None,
            "latency_ms": latency_ms,
            "detail": str(e),
        }


def check_service(components: Dict[str, str]) -> Dict:
    """Run multiple component checks in parallel."""
    futures = {
        EXECUTOR.submit(check_component, name, url): name
        for name, url in components.items()
    }

    results: List[Dict] = []
    for fut in as_completed(futures):
        results.append(fut.result())

    overall_ok = all(r["ok"] for r in results) if results else False
    failing = [r for r in results if not r["ok"]]
    return {"ok": overall_ok, "results": results, "failing": failing}


@app.route("/")
def home():
    return render_template("index.html", services=list(SERVICES.keys()))


@app.route("/api/status/<service>")
def api_status(service: str):
    service_key = service.lower()
    if service_key not in SERVICES:
        return jsonify({"error": f"Unknown service '{service}'."}), 404
    payload = check_service(SERVICES[service_key])
    return jsonify(payload)


@app.route("/api/manual-refresh/<service>", methods=["POST"])
def manual_refresh(service: str):
    """Manual refresh endpoint for POST requests."""
    return api_status(service)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)), debug=True)
