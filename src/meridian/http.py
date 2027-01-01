"""Bounded GETs. Store public request details and measurements, never raw bodies."""
import json
import os
import re
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


def local_setting(setting):
    if value := os.getenv(setting):
        return value
    if Path(".env").is_file():
        for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == setting:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                    return value[1:-1]
                return value
    return ""


def fred_key():
    key = local_setting("FRED_API_KEY")
    if key and not re.fullmatch("[a-z0-9]{32}", key):
        raise ValueError("Check FRED_API_KEY format locally")
    return key


def redact(text, key=""):
    if key:
        text = text.replace(key, "[redacted]")
    return re.sub(r"""(?i)((?:api_key|token|authorization|password)\s*[=:]\s*(?:Bearer )?)[^&\s"']+""",
                  r"\1[redacted]", text)


class NoRedirect(HTTPRedirectHandler):
    # Do not forward credentials, follow sign-in redirects or chase challenges.
    def redirect_request(self, *args):
        return None


MOSPI_LOGIN = "https://api.mospi.gov.in/api/users/login"


def mospi_login(timeout=18):
    username, password = local_setting("MOSPI_USERNAME"), local_setting("MOSPI_PASSWORD")
    if not (username and password):
        raise ValueError("Missing MoSPI settings")
    payload = json.dumps({"username": username, "password": password}).encode()
    row, body = _request("mospi_login", MOSPI_LOGIN, cap=16_384, payload=payload, timeout=timeout)
    token = ""
    if body:
        row["result"] = "api_error"
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("statusCode") is True:
            value = data.get("response")
            if isinstance(value, str) and value.isascii() and value.isprintable() and value.strip():
                token = value.strip()
                row["result"] = "authenticated"
    return row, token


def get(name, url, *, key="", cap=256_000, token="", timeout=18):
    return _request(name, url, key=key, cap=cap, token=token, timeout=timeout)


def _request(name, url, *, key="", cap, token="", payload=None, timeout=18):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or (key and parsed.netloc != "api.stlouisfed.org"):
        raise ValueError("Invalid audit destination")
    headers = {"User-Agent": "Meridian/0.1 source audit"}
    method = "GET"
    if payload is not None:
        if url != MOSPI_LOGIN or token or key:
            raise ValueError("Invalid login destination")
        headers["Content-Type"] = "application/json"
        method = "POST"
    if token:
        if parsed.netloc != "api.mospi.gov.in" or parsed.path not in (
                "/api/cpi/getCPIIndex", "/api/iip/getIIPMonthly"):
            raise ValueError("Invalid MoSPI destination")
        headers["Authorization"] = token
    if key:
        url += "&" + urlencode({"api_key": key})
    row = {"id": name, "method": method, "url": redact(url, key), "http": None, "bytes_read": 0,
               "result": "transport_error", "retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    start = monotonic()
    try:
        try:
            response = build_opener(NoRedirect).open(
                Request(url, data=payload, method=method, headers=headers),
                timeout=timeout)
        except HTTPError as error:
            response = error
        with response:
            row.update(http=response.status, media=response.headers.get_content_type(),
                       declared_bytes=response.headers.get("Content-Length"),
                       server_date=response.headers.get("Date"))
            if payload is None and response.headers.get("Retry-After"):
                row["retry_after"] = response.headers["Retry-After"]
            body = response.read(cap + 1)
        row.update(bytes_read=len(body))
        if payload is None:
            row["sha256_read"] = sha256(body).hexdigest()
        if len(body) > cap:
            row["result"] = "size_cap"
        elif response.status != 200:
            row["result"] = "http_error"
        else:
            row["result"] = "unclassified"
            return row, body
    except (HTTPException, OSError, ValueError) as exc:
        # Exceptions can echo the complete request URL and credentials.
        row["error"] = type(exc).__name__
    finally:
        row["elapsed_ms"] = round((monotonic() - start) * 1000)
    return row, b""
