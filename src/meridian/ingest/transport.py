"""Serial transport with bounded reads. Login material never enters data receipts."""

import json
import random
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from meridian import http

from .contracts import Retrieval, check, digest, now, safe_url


class ProviderError(Exception):
    def __init__(self, code, message, status=None):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class Payload:
    receipt: Retrieval
    body: bytes

    def json(self):
        return json.loads(self.body, parse_float=str, parse_constant=reject_constant)


def reject_constant(_):
    raise ValueError("invalid JSON number")


def retry_delay(header, attempt):
    delay = 2 ** (attempt - 1) + random.random()
    if header:
        try:
            if header.strip().isdigit():
                wait = int(header)
            else:
                wait = (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
            delay = max(delay, wait)
        except (TypeError, ValueError, OverflowError):
            return None
    return delay if delay <= 30 else None


class Client:
    def __init__(self, source, policy, *, request=None, sleep=time.sleep, clocks=None):
        self.source, self.policy = source, policy
        self.request = request or http.get
        self.sleep = sleep
        self.clocks = {} if clocks is None else clocks
        self.receipts = []
        self.payloads = {}
        self.key = self.token = ""

    def authenticate(self):
        if self.source in ("fred", "alfred"):
            self.key = http.fred_key()
            if not self.key:
                raise ProviderError("credential_required", "Set FRED_API_KEY locally")
        if self.source == "mospi":
            if not all(http.local_setting(k) for k in ("MOSPI_USERNAME", "MOSPI_PASSWORD")):
                raise ProviderError("credential_required", "Set MoSPI account settings locally")
            row, self.token = http.mospi_login(timeout=self.policy.timeout)
            if not self.token:
                raise ProviderError("authentication", "MoSPI login failed", row["http"])
            self.clocks[self.policy.host] = time.monotonic()

    def record(
        self, role, url, body, *, media, status, attempt=1, outcome="ok", size=None, checksum=None
    ):
        success = outcome == "ok"
        r = Retrieval(
            source=self.source,
            role=role,
            request_ref=url,
            retrieved_at=now(),
            size_bytes=len(body) if size is None else size,
            status=status,
            raw_payload_id=digest(body) if success else checksum,
            media=media,
            attempt=attempt,
            outcome=outcome,
        )
        self.receipts.append(r)
        if success:
            self.payloads[r.raw_payload_id] = body
        return Payload(r, body)

    def get(self, url, role="data"):
        safe_url(url)
        host = urlsplit(url).netloc
        p = self.policy
        check(
            host == p.host or (self.source == "mospi-release" and host == "mospi.gov.in"),
            "unapproved host",
        )
        for attempt in range(1, p.retries + 2):
            gap = p.interval - (time.monotonic() - self.clocks.get(host, -p.interval))
            if gap > 0:
                self.sleep(gap)
            row, body = self.request(
                role, url, timeout=p.timeout, cap=p.max_bytes, key=self.key, token=self.token
            )
            self.clocks[host] = time.monotonic()
            status = row["http"]
            outcome = row["result"]
            if status == 200 and outcome == "unclassified":
                for secret in (self.key, self.token):
                    if secret and secret.encode() in body:
                        raise ProviderError("sensitive_payload", "Credential echoed by provider")
                if (
                    not body
                    or row["media"] == "text/html"
                    or body.lstrip().lower().startswith((b"<!doctype html", b"<html"))
                ):
                    outcome = "unexpected_body"
                elif row["declared_bytes"] and int(row["declared_bytes"]) != len(body):
                    outcome = "incomplete"
                elif len(body) > p.max_bytes:
                    outcome = "size_cap"
                else:
                    return self.record(
                        role, url, body, media=row["media"], status=status, attempt=attempt
                    )
            self.record(
                role,
                url,
                b"",
                media=row.get("media"),
                status=status,
                size=row["bytes_read"],
                checksum=row.get("sha256_read"),
                attempt=attempt,
                outcome=outcome,
            )
            transient = status in (408, 429, 500, 502, 503, 504) or outcome in (
                "transport_error",
                "incomplete",
            )
            delay = retry_delay(row.get("retry_after"), attempt)
            if (
                not transient
                or delay is None
                or attempt > p.retries
                or (self.source == "oecd" and status == 429)
            ):
                code = "rate_limited" if status == 429 else outcome
                raise ProviderError(code, "Request failed. Inspect sanitized retrievals.", status)
            self.sleep(delay)
