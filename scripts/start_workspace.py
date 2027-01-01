"""Foreground Windows supervisor. Closing it also closes Next's descendants."""

import argparse
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
from contextlib import ExitStack
from ctypes import wintypes
from pathlib import Path
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]


def own_process_tree():
    # Every child inherits job membership. The OS closes the handle even on forced exit.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, args, result in (
        ("CreateJobObjectW", [ctypes.c_void_p, wintypes.LPCWSTR], wintypes.HANDLE),
        ("GetCurrentProcess", [], wintypes.HANDLE),
        ("SetInformationJobObject", [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD], wintypes.BOOL),
        ("AssignProcessToJobObject", [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
    ):
        fn = getattr(kernel, name)
        fn.argtypes, fn.restype = args, result

    class Limits(ctypes.Structure):
        _fields_ = [
            ("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
            ("flags", wintypes.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
            ("processes", wintypes.DWORD), ("affinity", ctypes.c_size_t),
            ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Limits), ("io", ctypes.c_ulonglong * 6), ("memory", ctypes.c_size_t * 4)]

    job = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        raise RuntimeError("Could not create Windows process job.")
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        raise RuntimeError("Could not assign Windows process job. Try a regular PowerShell window.")


def check_port(port):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"Port {port} is busy. Choose different ports or stop your existing service.") from exc


def checked_call(argv, cwd, error):
    if subprocess.run(argv, cwd=cwd, check=False).returncode:
        raise RuntimeError(error)


def preflight(node, frontend):
    checked_call([sys.executable, "-m", "pip", "check"], ROOT, "Restore Python dependencies with scripts/setup.ps1.")
    checked_call(
        [node, "-e", """
        const fs = require('node:fs')
        const { packages } = require('./package-lock.json')
        const app = require('./package.json')
        if (+process.versions.node.split('.')[0] < 22) process.exit(1)
        for (const name of Object.keys({...app.dependencies, ...app.devDependencies})) {
          const path = 'node_modules/' + name
          if (JSON.parse(fs.readFileSync(path + '/package.json')).version !== packages[path]?.version) process.exit(1)
        }
        """],
        frontend, "Use Node 22 or newer and run npm ci in frontend to restore locked dependencies.",
    )
    try:
        from meridian.service.registry import POINTER, load_registry
        from meridian.warehouse.build import verify

        _, meta = verify()
        registry_id = json.loads(POINTER.read_bytes())["registry_id"]
        registry = load_registry(registry_id)
        if registry.snapshot_id != meta["snapshot_id"] or not registry.predictions:
            raise RuntimeError("The model registry does not cover the active snapshot.")
    except Exception as exc:
        raise RuntimeError(
            f"Snapshot/model verification failed ({type(exc).__name__}). Check warehouse verify and service index."
        ) from exc
    return meta["snapshot_id"]


def ready(url, children, accept=lambda _: True, timeout=60):
    end = monotonic() + timeout
    opener = build_opener(ProxyHandler({}))
    while monotonic() < end:
        for name, proc in children:
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited during startup with code {proc.returncode}. See its output above.")
        try:
            with opener.open(url, timeout=3) as res:
                if accept(res):
                    return
        except (OSError, URLError, ValueError):
            pass
        sleep(0.25)
    raise RuntimeError(f"Startup did not become ready at {url} within {timeout}s.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=int, required=True)
    parser.add_argument("--web-port", type=int, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--production", action="store_true")
    args = parser.parse_args()

    children = []
    lifecycle = ExitStack()
    try:
        if not (1024 <= args.api_port <= 65535 and 1024 <= args.web_port <= 65535 and args.api_port != args.web_port):
            raise RuntimeError("Choose two different local ports between 1024 and 65535.")
        if not args.check:
            for port in (args.api_port, args.web_port):
                check_port(port)
        node = shutil.which("node")
        if node is None:
            raise RuntimeError("Node and npm are required. Restore the frontend dependencies with npm ci.")
        frontend = ROOT / "frontend"
        snapshot = preflight(node, frontend)
        print(f"Verified snapshot {snapshot}", flush=True)
        if args.check:
            return 0
        if os.name != "nt":
            raise RuntimeError("This supervisor requires Windows. Use the individual commands on other systems.")
        own_process_tree()
        from meridian.backfill.archive import writer

        try:
            lifecycle.enter_context(writer(ROOT / "data" / "workspace"))
        except OSError as exc:
            raise RuntimeError("A MERIDIAN developer launcher already owns the workspace build.") from exc
        env = {**os.environ, "MERIDIAN_API_URL": f"http://127.0.0.1:{args.api_port}",
               "NEXT_TELEMETRY_DISABLED": "1", "MERIDIAN_WORKSPACE_BUILD": "1"}
        next_cli = frontend / "node_modules" / "next" / "dist" / "bin" / "next"
        if args.production:
            proc = subprocess.Popen([node, str(next_cli), "build"], cwd=frontend, env=env)
            children.append(("Next build", proc))
            if proc.wait():
                raise RuntimeError("Next.js build failed. See its output above.")
            children.pop()
        children.append(("FastAPI", subprocess.Popen(
            [sys.executable, "-m", "meridian.service", "serve", "--port", str(args.api_port)], cwd=ROOT
        )))
        api = env["MERIDIAN_API_URL"]

        def matches_snapshot(response):
            body = json.load(response)
            return body["snapshot_id"] == snapshot and body["data"]["model_snapshot"] == snapshot

        ready(api + "/health", children, matches_snapshot)
        cmd = "start" if args.production else "dev"
        children.append(("Next.js", subprocess.Popen(
            [node, str(next_cli), cmd, "--hostname", "127.0.0.1", "--port", str(args.web_port)],
            cwd=frontend, env=env,
        )))
        web = f"http://127.0.0.1:{args.web_port}"
        ready(web + "/research/status", children, matches_snapshot)
        ready(web + "/", children)
        print(f"MERIDIAN ready at {web}. Press Ctrl+C to stop both services.", flush=True)
        while all(proc.poll() is None for _, proc in children):
            sleep(0.3)
        failed = next((name for name, proc in children if proc.poll() is not None))
        raise RuntimeError(f"{failed} exited. Stopping the remaining service.")
    except KeyboardInterrupt:
        return 0
    except (OSError, RuntimeError) as exc:
        print(f"MERIDIAN startup: {exc}", file=sys.stderr)
        return 1
    finally:
        for _, proc in reversed(children):
            if proc.poll() is None:
                proc.terminate()
        try:
            for _, proc in children:
                proc.wait(timeout=5)
        finally:
            lifecycle.close()


if __name__ == "__main__":
    raise SystemExit(main())
