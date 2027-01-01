# Local data
Git ignores all local data except this file. Keep Phase 01 receipts under `audit/`, controlled RBI inputs under `manual/` and immutable bounded ingestion runs under `ingest/`. Never commit raw payloads, local spreadsheets, tokens or credentials. Published evidence is summarized separately in `reports/`.

Phase 03 uses `backfill/2026-12-27/` with its own immutable runs, reservations, events and completion checkpoints. Keep all four together. Phase 02 smoke data does not count toward campaign coverage.

Phase 04 keeps canonical Parquet, DuckDB views, manifests and local query samples under `warehouse/`. Read `warehouse/CURRENT.json` to locate the active snapshot. Use the [warehouse CLI](../docs/WAREHOUSE.md) for verification.

Phase 05 records only registered snapshot references and append-only changes under `point_in_time/`. Retain their corresponding original ingest and warehouse files. See [temporal access](../docs/POINT_IN_TIME.md).

Phase 06 keeps private attempt logs, source manifests and accepted delta inputs in `operations/`. They must travel with the warehouse. Explicit backups under `exports/` are private unencrypted ZIP files. They are ignored by Git. See the [state transfer guide](../docs/REFRESH.md#private-state-migration).
