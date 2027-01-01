"""Bounded serial data collection. No mutation of the base archive or the audit catalogue."""

import time
from dataclasses import dataclass, field
from datetime import date

from meridian import http
from meridian.ingest.contracts import check
from meridian.ingest.runner import execute
from meridian.ingest.storage import Archive, inspect_run
from meridian.ingest.transport import Client, ProviderError
from meridian.warehouse.archive import reconcile_raw

from .merge import changes, descriptor, validate_economics


@dataclass
class Session:
    cfg: dict
    started: float = field(default_factory=time.monotonic)
    calls: int = 0
    received: int = 0
    clocks: dict = field(default_factory=dict)
    cache: dict = field(default_factory=dict)
    login: tuple | None = None

    def reserve(self, cap):
        if (
            self.calls >= self.cfg["max_requests"]
            or self.received + cap + 1 > self.cfg["transfer_bytes"]
            or time.monotonic() - self.started >= 60 * self.cfg["max_elapsed_minutes"]
        ):
            raise ProviderError("budget", "request, byte or elapsed limit")
        self.calls += 1

    def request(self, role, url, **kwargs):
        self.reserve(kwargs["cap"])
        result = http.get(role, url, **kwargs)
        self.received += result[0]["bytes_read"]
        return result


class DailyClient(Client):
    page_size = 500

    def __init__(self, source, policy, session, countries):
        super().__init__(source, policy, request=session.request, clocks=session.clocks)
        self.countries = countries
        self.session = session

    def authenticate(self):
        if self.source != "mospi":
            return super().authenticate()
        if self.session.login and time.monotonic() - self.session.login[0] < 720:
            self.token = self.session.login[1]
            return
        if not all(http.local_setting(k) for k in ("MOSPI_USERNAME", "MOSPI_PASSWORD")):
            raise ProviderError("credential_required", "MoSPI account settings missing")
        self.session.reserve(16384)
        row, self.token = http.mospi_login(timeout=self.policy.timeout)
        self.session.received += row["bytes_read"]
        if not self.token:
            raise ProviderError("authentication", "MoSPI login failed", row["http"])
        self.session.login = (time.monotonic(), self.token)
        self.clocks[self.policy.host] = time.monotonic()

    def get(self, url, role="data"):
        if url in self.session.cache:
            saved = self.session.cache[url]
            self.receipts.append(saved.receipt)
            self.payloads[saved.receipt.raw_payload_id] = saved.body
            return saved
        payload = super().get(url, role)
        if self.source in {"oecd", "wdi"}:
            self.session.cache[url] = payload
        return payload


def inspect_result(result, cat, prior, day):
    m, r, rows = inspect_run(result.path)
    check(m == result.manifest and r == result.registry and rows == list(result.observations))
    if m.error:
        raise ProviderError(m.error.code, "provider failure", m.error.http_status)
    if m.truncated:
        raise ProviderError("truncated", "narrow the range")
    if not rows:
        raise ProviderError("empty", "no rows in the selected range")
    reconcile_raw(result.path, m, r, rows)
    validate_economics(r, rows, cat, day)
    delta = changes(rows, prior)
    new = sum(row.slot not in prior for row in delta)
    return delta, new, len(delta) - new


def update_source(source, queries, cat, policy, prior, day, folder, session, log, local_file=None):
    """Commit scope is the provider. A rejected group contributes no delta."""
    archive = Archive(folder / "bundles")
    count, received = session.calls, session.received
    refs = []
    result = {
        "source": source,
        "status": "unchanged",
        "fetched_rows": 0,
        "new": 0,
        "revised": 0,
        "requests": 0,
        "response_bytes": 0,
        "runs": [],
        "failed": [],
        "edition_check": False,
    }
    lookup = [cat.resolve(q).series_id for q in queries]
    countries = sorted({q.country for q in queries})
    last_release = None
    try:
        for q in queries:
            client = DailyClient(source, cat.settings.providers[source], session, countries)
            if source == "imf":
                client.weo_horizon = q.end.year
            attempt = execute(cat, q, archive=archive, client=client, local_file=local_file)
            result["runs"].append(
                {
                    "path": attempt.path.relative_to(folder).as_posix(),
                    "run_id": attempt.manifest.run_id,
                    "series_id": attempt.manifest.series_id,
                }
            )
            delta, new, revised = inspect_result(attempt, cat, prior, day)
            result["fetched_rows"] += len(attempt.observations)
            log(
                "checked",
                source=source,
                series=attempt.manifest.series_id,
                records=len(attempt.observations),
                new=new,
                revised=revised,
            )
            if source == "imf":
                release = attempt.observations[0].source_release_id
                check(release and all(o.source_release_id == release for o in attempt.observations))
                check(
                    date.fromisoformat(attempt.observations[0].source_published_at[:10]) <= day,
                    "future edition timestamp",
                )
                if last_release is None:
                    last_release = release
                    result["edition"] = release
                    if (
                        not delta
                        and len(queries) > 1
                        and all(any(k[0] == s and k[3] == release for k in prior) for s in lookup)
                    ):
                        result["edition_check"] = True
                        break
                check(last_release == release, "mixed editions")
            if delta:
                refs.append(descriptor(attempt, delta))
                result["new"] += new
                result["revised"] += revised
        if refs:
            result["status"] = "changed"
    except (ProviderError, ValueError, KeyError, TypeError, IndexError) as e:
        result.update(
            status="failed",
            failed=lookup,
            error=e.code if isinstance(e, ProviderError) else "invalid_schema_or_metadata",
            http=e.status if isinstance(e, ProviderError) else None,
            new=0,
            revised=0,
        )
        refs = []
    result.update(requests=session.calls - count, response_bytes=session.received - received)
    return result, refs
