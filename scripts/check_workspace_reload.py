"""Use real saved registries and an isolated pointer to exercise API reload and rollback."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from meridian.backfill.archive import read, save
from meridian.ingest.contracts import check
from meridian.service import runtime
from meridian.service.app import create_app
from meridian.service.registry import POINTER, ROOT, load_registry


def main():
    active = read(POINTER)["registry_id"]
    snapshot = load_registry(active).snapshot_id
    older = next(
        path.stem for path in (ROOT / "registries").glob("*.json")
        if path.stem != active and load_registry(path.stem).snapshot_id == snapshot
    )
    with TemporaryDirectory(dir="data") as temp:
        pointer = Path(temp) / "CURRENT.json"
        save(pointer, {"registry_id": older})
        with patch.object(runtime, "POINTER", pointer), TestClient(create_app()) as client:
            prior = client.get("/api/v1/status")
            check(prior.json()["data"]["registry_id"] == older)
            old_issue = client.get("/api/v1/forecasts?target=ind_cpi").json()["data"]
            check(old_issue)
            save(pointer, {"registry_id": active})
            latest = client.get("/api/v1/status")
            check(latest.json()["data"]["registry_id"] == active and latest.json()["snapshot_id"] == snapshot)
            check(latest.headers["x-meridian-generation"] != prior.headers["x-meridian-generation"])
            last_good = client.get("/api/v1/forecasts?target=ind_cpi").json()["data"]
            check(last_good)

            # TEST ONLY. Invalid pointer in a temporary directory.
            save(pointer, {"registry_id": "invalid-reload-fixture"})
            stale = client.get("/api/v1/status")
            check(stale.json()["status"] == "stale" and stale.json()["data"]["registry_id"] == active)
            r = client.get("/api/v1/forecasts?target=ind_cpi")
            check(r.headers["x-meridian-state"] == "stale" and r.json()["data"] == last_good)
            save(pointer, {"registry_id": active})
            recovered = client.get("/api/v1/status")
            check(recovered.json()["status"] != "stale" and recovered.json()["data"]["registry_id"] == active)
    print("Real registry reload, temporary pointer failure, last-good forecasts and recovery passed.")


if __name__ == "__main__":
    main()
