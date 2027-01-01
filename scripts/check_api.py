"""Exercise each operation over a temporary loopback Uvicorn socket, then stop it."""

import json
import socket
from pathlib import Path
from threading import Thread
from time import monotonic, sleep

import httpx
import uvicorn

from meridian.service.app import create_app


def exercise(client):
    calls = set()

    def get(route, **params):
        path = "/api/v1" + route if route != "/health" else route
        response = client.get(path, params=params)
        response.raise_for_status()
        calls.add(("get", path))
        if "text/csv" in response.headers["content-type"]:
            return response.text
        return response.json()["data"]

    status = get("/health")
    for route in (
        "status",
        "countries",
        "indicators",
        "series",
        "sources",
        "quality",
        "runs",
        "regimes",
        "forecasts",
        "nowcasts",
        "scenarios",
    ):
        get("/" + route)
    get("/overview", country="IND")
    get("/perspectives", country="IND")
    get("/comparisons", indicator="real_gdp_growth", year=2024)
    get("/outlooks", country="IND", indicator="real_gdp_growth")
    get(
        "/observations",
        country="USA",
        series_id="fred.USA.cpi_headline",
        transformation="yoy",
        limit=3,
    )
    get("/revisions", series_id="alfred.USA.real_gdp")
    get("/inflation/decomposition", country="USA")
    get("/inflation/history", country="IND")
    get("/breaks", target="ind_cpi")
    get("/inflation/purchasing-power", country="IND", end="2026-11-01", years=5)
    body = client.get("/api/v1/status").json()
    report = client.post(
        "/api/v1/reports/brief",
        json={
            "scope": "both",
            "snapshot_id": body["snapshot_id"],
            "registry_id": body["data"]["registry_id"],
        },
    )
    report.raise_for_status()
    if not report.content.startswith(b"%PDF-"):
        raise RuntimeError("Missing research report")
    calls.add(("post", "/api/v1/reports/brief"))
    models = get("/models", task="nowcast", stage=3)
    ids = {m["family"]: m["model_id"] for m in models}
    get("/models/detail", model_id=ids["ridge"])
    get("/backtests", model_id=ids["ridge"], split="test")
    match = get("/backtests/compare", left=ids["ridge"], right=ids["persistence"])
    get("/exports/metrics", limit=5)
    calls.remove(("get", "/api/v1/exports/metrics"))
    calls.add(("get", "/api/v1/exports/{dataset}"))
    spec = json.loads(Path("config/scenario_examples.json").read_bytes())[2]
    response = client.post("/api/v1/scenarios", json=spec)
    response.raise_for_status()
    calls.add(("post", "/api/v1/scenarios"))
    paths = client.get("/openapi.json").json()["paths"]
    expected = {(method, path) for path, verbs in paths.items() for method in verbs}
    if expected != calls:
        raise RuntimeError("Not all API operations were exercised")
    print(
        json.dumps(
            {
                "operations": len(calls),
                "paths": len(paths),
                "models": status["models"],
                "matched_n": match["left_metrics"]["n"],
                "scenario_delta": response.json()["data"]["steps"][-1]["delta_pp"][
                    "point"
                ],
            }
        )
    )


def main():
    app = create_app()
    config = uvicorn.Config(
        app, access_log=False, proxy_headers=False, log_level="warning"
    )
    server = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 45
            while not server.started:
                if not thread.is_alive() or monotonic() > deadline:
                    raise RuntimeError("Server failed to start")
                sleep(0.05)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False
            ) as client:
                exercise(client)
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError("Server did not exit")


if __name__ == "__main__":
    main()
