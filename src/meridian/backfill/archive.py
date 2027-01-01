"""Single-writer campaign ledger. A receipt is durable before its request starts."""

import json
import os
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
from uuid import uuid4

from meridian import http
from meridian.ingest.contracts import check, digest, identity, now
from meridian.ingest.storage import Archive, inspect_run
from meridian.ingest.transport import Client, Payload, ProviderError


def size(root):
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name("." + uuid4().hex + ".tmp")
    with temp.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def save(path, record):
    atomic(path, (json.dumps(record, sort_keys=True, default=str) + "\n").encode())


@contextmanager
def writer(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "writer.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def read(path):
    return json.loads(path.read_bytes())


class Limit(Exception):
    pass


class Campaign(Archive):
    def __init__(self, root, cfg):
        super().__init__(root / "runs")
        self.home = root
        self.cfg = cfg
        self.used = size(root)
        self.calls = Counter()
        self.bytes = 0
        self.clocks = {}
        self.cache = {}
        self.login = None
        self.success = {}
        self.pending = 0
        for path in sorted((root / "requests").glob("*.json")):
            item = read(path)
            self.calls[item["source"]] += 1
            self.bytes += item["bytes"] if "bytes" in item else item["reserved"]
            elapsed = (now() - datetime.fromisoformat(item["at"])).total_seconds()
            self.clocks[item["host"]] = max(self.clocks.get(item["host"], 0), time.monotonic() - elapsed)
        for ck in (root / "checkpoints").glob("*.json"):
            item = read(ck)
            if item["state"] in ("success", "empty"):
                self.success[ck.stem] = item

    def room(self, n):
        # Include a reserve for progress and state metadata.
        if self.used + n + 16_384 > self.cfg.max_archive_bytes:
            raise Limit("storage budget reached")

    def before_publish(self, stage):
        n = size(stage)
        self.room(n)
        self.pending = n

    def publish(self, record, registry, rows, bodies):
        m, path = super().publish(record, registry, rows, bodies)
        self.used += self.pending
        return m, path

    def write(self, path, item):
        self.room(len(json.dumps(item, default=str)) + 1024)
        old = path.stat().st_size if path.exists() else 0
        save(path, item)
        self.used += path.stat().st_size - old

    def reserve(self, source, host, cap, job, role):
        if (
            self.calls.total() >= self.cfg.max_requests
            or self.calls[source] >= self.cfg.source_requests[source]
        ):
            raise Limit("request budget reached")
        if self.bytes + cap + 1 > self.cfg.max_download_bytes:
            raise Limit("download budget reached")
        self.room(cap + 8192)
        path = self.home / "requests" / f"{self.calls.total() + 1:06d}.json"
        check(not path.exists(), "request ledger needs review")
        item = {
            "source": source,
            "host": host,
            "role": role,
            "job": job.key,
            "reserved": cap + 1,
            "at": now().isoformat(),
        }
        self.write(path, item)
        self.calls[source] += 1
        self.bytes += cap + 1
        return path, item

    def settle(self, reservation, row):
        path, item = reservation
        self.bytes += row["bytes_read"] - item["reserved"]
        item.update(bytes=row["bytes_read"], http=row["http"], result=row["result"], at=now().isoformat())
        self.write(path, item)

    def verify(self, job):
        item = self.success.get(job.key)
        if not item:
            return False
        path = self.home / item["path"]
        check(path.resolve().is_relative_to(self.root.resolve()))
        check(
            digest((path / "manifest.json").read_bytes()) == item["manifest_sha256"], "corrupt checkpoint"
        )
        m, _, _ = inspect_run(path)
        check(item == read(self.home / "events" / (m.run_id + ".json")), "event and checkpoint disagree")
        check(
            m.query == job.query
            and m.series_id == job.sid
            and m.run_id == path.name
            and m.state == item["state"]
            and m.records == item["records"]
            and not m.truncated
        )
        return True

    def checkpoint(self, job, result, counts):
        m = result.manifest
        check(not m.truncated, "truncation requires narrower job")
        check(m.series_id == job.sid and m.query == job.query)
        item = {
            "job": job.key,
            "kind": job.kind,
            "query": m.query.model_dump(mode="json"),
            "path": result.path.relative_to(self.home).as_posix(),
            "state": m.state,
            "records": m.records,
            "source_rows": counts,
            "manifest_sha256": digest((result.path / "manifest.json").read_bytes()),
        }
        self.write(self.home / "events" / (m.run_id + ".json"), item)
        if m.state in ("success", "empty"):
            self.write(self.home / "checkpoints" / (job.key + ".json"), item)
            self.success[job.key] = item
            self.verify(job)

    def recover(self, jobs):
        """Reconcile a crash after rename or event creation but before checkpoint publication."""
        known = {j.query.model_dump_json(): j for j in jobs}
        for path in self.root.glob("*/*/*/manifest.json"):
            event = self.home / "events" / (path.parent.name + ".json")
            if event.exists():
                item = read(event)
                if item["state"] in ("success", "empty") and item["job"] not in self.success:
                    self.write(self.home / "checkpoints" / (item["job"] + ".json"), item)
                    self.success[item["job"]] = item
                continue
            m, r, obs = inspect_run(path.parent)
            job = known.get(m.query.model_dump_json())
            if not job:
                continue
            from meridian.ingest.runner import Result

            counts = {}
            for rec in m.retrievals:
                if rec.role == "data" and rec.stored:
                    payload = Payload(
                        rec, (path.parent / "raw" / (rec.raw_payload_id + ".bin")).read_bytes()
                    )
                    counts[identity(rec.source, rec.request_ref)] = source_rows(rec.source, payload)
            self.checkpoint(job, Result(m, r, tuple(obs), path.parent), counts)


class HistoricalClient(Client):
    page_size = 500

    def __init__(self, job, catalogue, campaign, countries):
        self.job, self.campaign = job, campaign
        self.countries = countries
        self.release = job.kind if job.query.source == "mospi-release" else None
        self.counts = {}
        super().__init__(
            job.query.source,
            catalogue.settings.providers[job.query.source],
            request=self.bounded,
            clocks=campaign.clocks,
        )

    def authenticate(self):
        if self.source != "mospi":
            return super().authenticate()
        if not all(http.local_setting(k) for k in ("MOSPI_USERNAME", "MOSPI_PASSWORD")):
            raise ProviderError("credential_required", "MoSPI credentials missing")
        state = self.campaign
        if state.login and time.monotonic() - state.login[0] < 720:
            self.token = state.login[1]
            return
        ticket = state.reserve(self.source, self.policy.host, 16384, self.job, "login")
        data, token = http.mospi_login(timeout=self.policy.timeout)
        state.settle(ticket, data)
        if not token:
            raise ProviderError("authentication", "MoSPI login failed", data["http"])
        self.token = token
        state.login = (time.monotonic(), token)
        state.clocks[self.policy.host] = time.monotonic()

    def bounded(self, role, url, **kwargs):
        try:
            ticket = self.campaign.reserve(self.source, self.policy.host, kwargs["cap"], self.job, role)
        except Limit as e:
            raise ProviderError("budget", str(e)) from None
        row, body = http.get(role, url, **kwargs)
        self.campaign.settle(ticket, row)
        return row, body

    def get(self, url, role="data"):
        key = identity(self.source, url)
        state = self.campaign
        if key in state.cache:
            payload = state.cache[key]
            self.receipts.append(payload.receipt)
            self.payloads[payload.receipt.raw_payload_id] = payload.body
        else:
            payload = super().get(url, role)
            if self.source in ("wdi", "oecd", "mospi-release") or role == "series":
                state.cache[key] = payload
        if role == "data":
            self.counts[key] = source_rows(self.source, payload)
        return payload


def source_rows(source, payload):
    if source == "oecd":
        import csv

        return sum(1 for _ in csv.reader(payload.body.decode("utf-8-sig").splitlines())) - 1
    data = payload.json()
    if source == "wdi":
        return len(data[1] or [])
    if source == "imf":
        return sum(len(s["observations"]) for s in data["data"]["dataSets"][0].get("series", {}).values())
    if source == "mospi":
        return len(data.get("data", []))
    return len(data["observations"])
