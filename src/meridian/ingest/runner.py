"""One provider series per immutable run. No network calls on planning paths."""

from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from .contracts import Failure, Manifest, Observation, Query, Registry, now
from .providers.fred import Fred
from .providers.imf import WEO
from .providers.mospi import MoSPI
from .providers.oecd import OECD
from .providers.rbi import RBI
from .providers.releases import Release
from .providers.wdi import WDI
from .storage import Archive
from .transport import Client, ProviderError

ADAPTERS = {
    "fred": Fred,
    "alfred": Fred,
    "imf": WEO,
    "wdi": WDI,
    "mospi": MoSPI,
    "mospi-release": Release,
    "oecd": OECD,
    "rbi": RBI,
}


@dataclass(frozen=True)
class Result:
    manifest: Manifest
    registry: Registry
    observations: tuple[Observation, ...]
    path: Path | None

    def summary(self):
        m = self.manifest
        return {
            "state": m.state,
            "series": m.series_id,
            "run_id": m.run_id,
            "requests": sum(r.role != "local_extract" for r in m.retrievals),
            "records": m.records,
            "missing": sum(r.status == "missing" for r in self.observations),
            "repeats": m.repeats,
            "revisions": m.revisions,
            "truncated": m.truncated,
            "path": str(self.path) if self.path else None,
            "error": m.error.model_dump() if m.error else None,
        }


def execute(catalogue, query: Query, *, archive=None, client=None, local_file=None, clocks=None, adapter_type=None):
    archive = archive or Archive()
    policy = catalogue.settings.providers[query.source]
    client = client or Client(query.source, policy, clocks=clocks)
    adapter = (adapter_type or ADAPTERS[query.source])(catalogue, query, client)
    started = now()
    if isinstance(adapter, RBI):
        adapter.file = local_file
    error = None
    try:
        client.authenticate()
        adapter.fetch()
    except ProviderError as exc:
        error = Failure(code=exc.code, message=str(exc), http_status=exc.status)
    except Exception as exc:  # noqa: BLE001 - isolate parser failures at the provider boundary
        # Parsers may embed raw input or a credential-bearing URL in exception messages.
        error = Failure(code="invalid_payload", message="Rejected response: " + type(exc).__name__)

    reg = adapter.reg
    rows = [] if error else sorted(adapter.rows.values(), key=lambda r: r.period_start)
    repeats = revisions = 0
    if rows:
        rows, repeats, revisions = archive.reconcile(reg, rows)
    receipts = tuple(
        r.model_copy(update={"stored": bool(not error and policy.retain_raw and r.outcome == "ok")})
        for r in client.receipts
    )
    manifest = Manifest(
        run_id=uuid4().hex,
        query=query,
        series_id=reg.series_id,
        started_at=started,
        completed_at=now(),
        records=len(rows),
        repeats=repeats,
        revisions=revisions,
        duplicates=adapter.duplicates,
        truncated=adapter.truncated,
        retrievals=receipts,
        error=error,
        checksums={},
        state="failed" if error else "success" if rows else "empty",
    )
    manifest, path = archive.publish(manifest, reg, rows, client.payloads)
    return Result(manifest, reg, tuple(rows), path)
