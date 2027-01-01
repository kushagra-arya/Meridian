"""Restore a pinned serving bundle into an isolated workspace before startup."""

import hashlib
import re
import shutil
import tarfile
from contextlib import chdir, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MIB = 1024 * 1024
MAX_DOWNLOAD = 256 * MIB
MAX_EXPANDED = 512 * MIB
MAX_ENTRIES = 10_000
SERVING_DIRS = {"warehouse", "service", "models", "coverage", "point_in_time"}
REQUIRED_FILES = ("warehouse/CURRENT.json", "service/CURRENT.json")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download_bundle(url, checksum, destination, token):
    endpoint = urlsplit(url)
    if (
        endpoint.scheme != "https"
        or not endpoint.hostname
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.fragment
    ):
        raise ValueError("Bundle URL must be a direct HTTPS URL")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
        raise ValueError("A SHA-256 digest is required")

    opener = build_opener(NoRedirect())
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = Request(url, headers=headers)
    downloaded = 0
    digest = hashlib.sha256()
    deadline = monotonic() + 120
    with opener.open(request, timeout=15) as response, destination.open("xb") as archive:
        if response.status != 200:
            raise ValueError("Expected the complete bundle")
        while chunk := response.read1(MIB):
            downloaded += len(chunk)
            if downloaded > MAX_DOWNLOAD or monotonic() > deadline:
                raise ValueError("Bundle download exceeded its limits")
            digest.update(chunk)
            archive.write(chunk)
    if digest.hexdigest() != checksum.lower():
        raise ValueError("Bundle checksum mismatch")


def unpack_bundle(archive, data):
    expanded = 0
    with tarfile.open(archive, "r:gz") as bundle:
        for index, entry in enumerate(bundle, start=1):
            parts = entry.name.rstrip("/").split("/")
            if (
                parts[0] not in SERVING_DIRS
                or any(not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*", part) for part in parts)
                or any(part.endswith(".") or Path(part).is_reserved() for part in parts)
                or not (entry.isfile() or entry.isdir())
                or entry.sparse is not None
                or (len(parts) == 1 and not entry.isdir())
            ):
                raise ValueError("Unsupported entry in serving bundle")
            expanded += entry.size
            if index > MAX_ENTRIES or expanded > MAX_EXPANDED:
                raise ValueError("Bundle exceeds extraction limits")
            target = data.joinpath(*parts)
            if entry.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(entry) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, MIB)

    if not (data / "models").is_dir() or any(not (data / p).is_file() for p in REQUIRED_FILES):
        raise ValueError("Bundle is missing the warehouse or model registry")


@contextmanager
def restored_workspace(url, checksum, token):
    source = Path.cwd()
    with TemporaryDirectory(prefix="meridian-serving-") as temp:
        root = Path(temp)
        archive = root / "bundle.tar.gz"
        download_bundle(url, checksum, archive, token)
        unpack_bundle(archive, root / "data")
        archive.unlink()
        for directory in ("config", "reports"):
            shutil.copytree(source / directory, root / directory)
        with chdir(root):
            yield
