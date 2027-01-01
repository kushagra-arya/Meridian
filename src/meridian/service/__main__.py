"""Management commands and API server."""

import argparse
import json
import os
import re
from contextlib import nullcontext
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description="Local MERIDIAN API")
    sub = p.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--allowed-host", action="append", default=[])
    serve.add_argument("--dev-cors", action="store_true")
    serve.add_argument("--restore-bundle", action="store_true")
    for name in ("index", "schema", "plan", "train", "infer"):
        sub.add_parser(name)
    args = p.parse_args()
    if args.cmd == "schema":
        from .app import create_app

        path = Path("docs/openapi.json")
        path.write_text(json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n", encoding="utf8")
        print(path)
        return
    if args.cmd == "serve":
        import uvicorn

        from .app import create_app
        from .hosting import restored_workspace

        token = os.environ.get("MERIDIAN_API_TOKEN", "")
        if (args.restore_bundle or token) and not re.fullmatch(r"[A-Za-z0-9._~+/-]{32,}={0,2}", token):
            p.error("Set MERIDIAN_API_TOKEN to a bearer token of at least 32 characters.")
        workspace = nullcontext()
        if args.restore_bundle:
            workspace = restored_workspace(
                os.environ.get("MERIDIAN_BUNDLE_URL", ""),
                os.environ.get("MERIDIAN_BUNDLE_SHA256", ""),
                os.environ.get("MERIDIAN_BUNDLE_TOKEN"),
            )

        try:
            with workspace:
                app = create_app(
                    development=args.dev_cors,
                    allowed_hosts=args.allowed_host,
                    api_token=token or None,
                )
                if args.restore_bundle:
                    snapshot = app.state.store.current()
                    if snapshot.get_registry().snapshot_id != snapshot.sid:
                        raise ValueError("Registry belongs to another warehouse snapshot")
                uvicorn.run(
                    app,
                    host=args.host,
                    port=args.port,
                    access_log=False,
                    proxy_headers=False,
                    limit_concurrency=24,
                    timeout_keep_alive=5,
                    workers=1 if args.restore_bundle else None,
                )
        except Exception:
            if not args.restore_bundle:
                raise
            # Download exceptions can contain private URLs, request headers or local paths.
            p.error("Hosted startup failed. Check the bundle URL, checksum, and matching warehouse and registry.")
        return
    from meridian.backfill.archive import save, writer
    from meridian.ingest.contracts import now

    from .batch import batch
    from .registry import ROOT, publish

    try:
        with writer(ROOT / "batch"):
            result = publish() if args.cmd == "index" else batch(args.cmd)
            if args.cmd == "index" or result.get("published"):
                save(ROOT / "batch_status.json", {"status": "success", "time": now()})
        print(json.dumps(result, indent=2))
    except Exception as exc:  # noqa: BLE001 - never print local paths or input payloads in operator logs
        if args.cmd != "plan":
            save(ROOT / "batch_status.json", {"status": "failed", "time": now(), "command": args.cmd})
        p.error(
            f"{args.cmd} failed ({type(exc).__name__}). Check local snapshot and artifact integrity."
        )


if __name__ == "__main__":
    main()
