"""Offline synthetic fixtures for contract and error tests. No provider traffic."""

import csv
import json
import unittest
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from openpyxl import Workbook

from meridian.ingest.contracts import Query, digest, period, precision
from meridian.ingest.providers.imf import classify, cutoff_year
from meridian.ingest.providers.rbi import HEADER
from meridian.ingest.registry import Catalogue
from meridian.ingest.runner import execute
from meridian.ingest.storage import Archive, inspect_run, validate_path
from meridian.ingest.transport import Client, ProviderError, retry_delay

CODE = "NY.GDP.MKTP.KD.ZG"
TITLE = "GDP growth (annual %)"


def make_query(source="wdi", series=CODE, country="IND", start="2023-01-01", end="2024-12-31", **kwargs):
    return Query(source=source, country=country, series=series, start=start, end=end, **kwargs)


def reply(value, status=200, after=None, media="application/json"):
    body = value if isinstance(value, bytes) else json.dumps(value).encode()
    outcome = "unclassified" if status == 200 else "http_error" if status else "transport_error"
    return (
        {
            "http": status,
            "media": media,
            "result": outcome,
            "bytes_read": len(body),
            "declared_bytes": None,
            "retry_after": after,
            "sha256_read": digest(body) if status else None,
        },
        body if status == 200 else b"",
    )


def definition():
    return reply(
        [
            {},
            [
                {
                    "id": CODE,
                    "name": TITLE,
                    "source": {"id": "2"},
                    "sourceNote": "Synthetic definition",
                    "sourceOrganization": "Fixture",
                }
            ],
        ]
    )


def cell(year=2024, value="1.2300", iso="IND"):
    return {
        "date": str(year),
        "value": value,
        "obs_status": "",
        "decimal": 2,
        "countryiso3code": iso,
        "indicator": {"id": CODE, "value": TITLE},
    }


def wdi_page(*rows, page=1, total=None, size=4):
    count = len(rows) if total is None else total
    return reply(
        [
            {
                "page": page,
                "pages": (count + size - 1) // size,
                "total": count,
                "per_page": size,
                "sourceid": "2",
                "lastupdated": "2025-01-01",
            },
            rows,
        ]
    )


class Ingestion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = Catalogue()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.archive = Archive(self.root / "archive")

    def client(self, source, responses):
        c = Client(
            source,
            self.catalogue.settings.providers[source],
            request=Mock(side_effect=responses),
            sleep=Mock(),
        )
        c.authenticate = Mock()  # synthetic only, do not read actual credentials
        return c

    def fetch(self, *responses, query=None):
        query = query or make_query()
        return execute(
            self.catalogue, query, archive=self.archive, client=self.client(query.source, responses)
        )

    def test_wdi_preserves_null_precision_and_first_seen(self):
        first = self.fetch(definition(), wdi_page(cell(), cell(2023, None)))
        self.assertEqual(first.manifest.state, "success")
        null, value = first.observations
        self.assertEqual((null.value_native, null.status), (None, "missing"))
        self.assertEqual(value.value_native, "1.2300")
        self.assertIsNone(value.source_published_at)
        self.assertEqual(value.availability_basis, "local_first_seen")
        self.assertNotEqual(value.available_at, str(value.period_end))
        again = self.fetch(definition(), wdi_page(cell(), cell(2023, None)))
        self.assertEqual(again.manifest.repeats, 2)
        self.assertEqual(again.observations[-1].first_seen_at, value.first_seen_at)
        self.assertEqual(again.observations[-1].raw_payload_id, value.raw_payload_id)
        self.assertNotEqual(first.path, again.path)
        changed = self.fetch(definition(), wdi_page(cell(value="1.2400")))
        self.assertEqual(changed.manifest.revisions, 1)
        self.assertEqual(inspect_run(first.path)[2][-1].value_native, "1.2300")

    def test_aggregate_filter_and_empty(self):
        result = self.fetch(definition(), wdi_page(cell(iso="WLD"), cell()))
        self.assertEqual(len(result.observations), 1)
        self.assertEqual(self.fetch(definition(), wdi_page()).manifest.state, "empty")
        with self.assertRaises(ValueError):
            self.catalogue.resolve(make_query(country="WLD"))
        with self.assertRaises(ValueError):
            make_query(country="IN")

    def test_pagination_and_stale_page(self):
        q = make_query(start="2020-01-01")
        p1 = wdi_page(*[cell(year) for year in range(2024, 2020, -1)], total=5)
        ok = self.fetch(definition(), p1, wdi_page(cell(2020), page=2, total=5), query=q)
        self.assertEqual(ok.manifest.records, 5)
        stale = self.fetch(definition(), p1, p1, query=q)
        self.assertEqual(stale.manifest.state, "failed")
        self.assertFalse(stale.observations)

    def test_duplicate_and_conflicts(self):
        exact = self.fetch(definition(), wdi_page(cell(), cell()))
        self.assertEqual((exact.manifest.records, exact.manifest.duplicates), (1, 1))
        conflict = self.fetch(definition(), wdi_page(cell(), cell(value=2)))
        self.assertEqual(conflict.manifest.error.code, "conflict")
        self.assertFalse((conflict.path / "raw").exists())

    def test_changed_schema_malformed_and_http200_errors(self):
        old = self.fetch(definition(), wdi_page(cell()))
        for invalid in (
            reply(b"not JSON"),
            reply([{"message": []}]),
            wdi_page({"date": "2024"}),
            reply(b"<html>challenge", media="text/html"),
            wdi_page(cell(value="NaN")),
        ):
            result = self.fetch(definition(), invalid)
            self.assertEqual(result.manifest.state, "failed")
            self.assertEqual(validate_path(old.path), old.manifest)

    def test_retry_and_permanent_failures(self):
        for status in (400, 401, 403, 404):
            c = self.client("wdi", [reply(None, status)])
            with self.assertRaises(ProviderError) as caught:
                c.get("https://api.worldbank.org/v2")
            self.assertEqual(caught.exception.status, status)
            self.assertEqual(c.request.call_count, 1)
        for status in (None, 429, 500, 503):
            c = self.client("wdi", [reply(None, status, after="3"), reply({})])
            self.assertEqual(c.get("https://api.worldbank.org/v2").json(), {})
            self.assertEqual(c.request.call_count, 2)
            self.assertEqual(c.sleep.call_args_list[0].args, (3,))
        c = self.client("wdi", [reply(None, None)] * 3)
        with self.assertRaises(ProviderError):
            c.get("https://api.worldbank.org/v2")
        self.assertEqual(c.request.call_count, 3)
        self.assertIsNone(retry_delay("3600", 1))
        self.assertIsNone(retry_delay("malformed", 1))
        self.assertIsNone(retry_delay("Wed, 01 Jan 2098 00:00:00 GMT", 1))

    def test_oecd_stop_throttle_and_unapproved_host(self):
        c = self.client("oecd", [reply(None, 429)])
        with self.assertRaises(ValueError):
            c.get("https://example.org/data")
        with self.assertRaises(ProviderError):
            c.get("https://sdmx.oecd.org/public/rest")
        self.assertEqual(c.request.call_count, 1)

    def test_bounds_and_registry(self):
        with self.assertRaises(ValueError):
            make_query(start="2025-01-01")
        with self.assertRaises(ValueError):
            make_query(limit=501)
        with self.assertRaises(ValueError):
            self.catalogue.resolve(make_query(series="not_a_series"))
        with self.assertRaises(ValueError):
            self.catalogue.resolve(make_query(start="1980-01-01"))
        with self.assertRaises(ValueError):
            make_query(source="alfred", series="GDPC1", country="USA")
        self.assertEqual(self.catalogue.entries["fred.USA.real_gdp"].scale, 9)
        self.assertEqual(self.catalogue.entries["mospi-release.IND.real_gdp"].base_year, "2022-23")

    def test_fred_vintage_and_missing_dot(self):
        query = make_query("alfred", "GDPC1", "USA", "2023-10-01", "2024-03-31", as_of="2024-06-30")
        meta = self.catalogue.evidence["fred_meta:GDPC1"]["metadata"]
        info = reply({"seriess": [dict(meta, id="GDPC1")]})
        vintages = reply({"vintage_dates": ["2024-06-28"]})
        rt = {"realtime_start": "2024-06-30", "realtime_end": "2024-06-30"}
        rows = [dict(rt, date="2023-10-01", value="."), dict(rt, date="2024-01-01", value="1.00")]
        payload = dict(rt, count=2, offset=0, observations=rows)
        result = self.fetch(info, vintages, reply(payload), query=query)
        first = result.observations[0]
        self.assertEqual((first.status, first.value_native), ("missing", "."))
        self.assertEqual(first.available_at, "2024-06-30")
        self.assertEqual(first.availability_precision, "date")
        self.assertIsNone(first.source_published_at)
        wrong = self.fetch(info, vintages, reply(dict(payload, realtime_end="2024-06-29")), query=query)
        self.assertEqual(wrong.manifest.state, "failed")

    def test_calendar_release_precision_and_weo(self):
        self.assertEqual(period(date(2024, 2, 1), "M")[1], date(2024, 2, 29))
        self.assertEqual(period(date(2024, 4, 1), "A")[1], date(2025, 3, 31))
        self.assertEqual(period(date(2024, 7, 1), "Q")[1], date(2024, 9, 30))
        self.assertEqual(precision("2024-09-13"), "date")
        self.assertEqual(precision(None), "unknown")
        self.assertEqual(precision("2024-09-13T14:00:00Z"), "timestamp")
        self.assertEqual(cutoff_year("FY2025/26"), 2025)
        for year, expected in ((2023, "published"), (2024, "estimate"), (2026, "projected")):
            self.assertEqual(classify(year, 2023, [2026])[0], expected)
        self.assertEqual(classify(2025, None, [2025])[0], "unknown")

    def test_mospi_dimensions_and_raw_retention(self):
        q = make_query("mospi", "iip_legacy_mining", start="2024-01-01", end="2024-01-31")
        self.assertEqual(
            self.catalogue.mappings["mospi.IND.iip_legacy_mining"]["receipt_series"], "2011-12/Mining"
        )

        def page(category, n, base="2011-12"):
            data = [
                {
                    "year": 2024,
                    "month": "January",
                    "base_year": base,
                    "type": "Sectoral",
                    "category": category,
                    "sub_category": "",
                    "index": "100.40",
                }
            ]
            return reply(
                {
                    "statusCode": True,
                    "data": data,
                    "meta_data": {"page": n, "totalRecords": 2, "totalPages": 2, "recordPerPage": 1},
                }
            )

        result = self.fetch(page("Manufacturing", 1), page("Mining", 2), query=q)
        self.assertEqual(result.observations[0].attributes["category"], "Mining")
        self.assertFalse((result.path / "raw").exists())
        self.assertEqual(self.fetch(page("Mining", 1, "2022-23"), query=q).manifest.state, "failed")

    def test_dry_run_no_network_or_data_writes(self):
        from meridian.__main__ import main

        with (
            patch("sys.argv", ["meridian", "smoke", "--dry-run"]),
            patch("sys.stdout", StringIO()),
            patch("meridian.ingest.cli.execute") as execute_mock,
            patch("pathlib.Path.write_bytes") as write,
        ):
            self.assertEqual(main(), 0)
            execute_mock.assert_not_called()
            write.assert_not_called()

    def test_deterministic_payload_checksum_and_tamper(self):
        raw = wdi_page(cell())
        result = self.fetch(definition(), raw)
        key = digest(raw[1])
        path = result.path / "raw" / (key + ".bin")
        self.assertEqual(path.read_bytes(), raw[1])
        self.assertEqual(validate_path(path), result.manifest)
        path.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            validate_path(path)

    def test_wire_version_and_unknown_fields(self):
        run = self.fetch(definition(), wdi_page(cell()))
        for model in (run.registry, run.manifest, run.observations[0]):
            body = model.model_dump(mode="json")
            for extra in ({"schema_version": 33}, {"unknown": True}):
                with self.assertRaises(ValueError):
                    type(model).model_validate_json(json.dumps({**body, **extra}))
            body.pop("schema_version")
            with self.assertRaises(ValueError):
                type(model).model_validate_json(json.dumps(body))

    def test_oversize_and_limits(self):
        invalid = reply(b"x" * 512_001)
        result = self.fetch(invalid)
        self.assertEqual(result.manifest.error.code, "size_cap")
        result = self.fetch(definition(), wdi_page(cell(), total=2, size=1), query=make_query(limit=1))
        self.assertTrue(result.manifest.truncated)
        self.assertEqual(result.manifest.records, 1)
        self.assertEqual(len(result.manifest.retrievals), 2)

    def test_mospi_pinned_release_rejects_changes(self):
        q = make_query("mospi-release", "real_gdp", start="2026-04-01", end="2026-09-30")
        result = self.fetch(reply(b"%PDF-synthetic", media="application/pdf"), query=q)
        self.assertEqual(result.manifest.error.code, "release_changed")
        self.assertEqual(result.manifest.records, 0)

    def test_edition_is_separate_from_retrieval_and_payload(self):
        def weo_fixture(publication, cutoff, value):
            keys = [
                {"id": dim, "values": [{"id": member}]}
                for dim, member in zip(("COUNTRY", "INDICATOR", "FREQUENCY"), ("IND", "NGDP_RPCH", "A"))
            ]
            shape = {
                "links": [{"urn": "fixture=IMF.RES:WEO(9.0.0)"}],
                "dimensions": {
                    "series": keys,
                    "observation": [{"id": "TIME_PERIOD", "values": [{"value": "2026"}]}],
                },
                "attributes": {
                    "dataSet": [{"id": "PUBLICATION_DATE"}, {"id": "OTHER", "values": [{}]}],
                    "series": [{"id": "SCALE", "values": [{"id": "0"}]}],
                    "dimensionGroup": [
                        {"id": "UNIT", "values": [{"id": "PT"}]},
                        {"id": "LATEST_ACTUAL_ANNUAL_DATA"},
                        {"id": "START_END_MONTHS_OF_REPORTING_YEAR"},
                    ],
                },
            }
            ds = {
                "structure": 0,
                "attributes": [[publication], 0],
                "series": {"0:0:0": {"attributes": [0], "observations": {"0": [value]}}},
                "dimensionGroupAttributes": {":0::": [0], "0:0::": [None, [cutoff], ["April/March"]]},
            }
            return reply({"data": {"structures": [shape], "dataSets": [ds]}})

        q = make_query("imf", "NGDP_RPCH", start="2026-04-01", end="2027-03-31")
        first = self.fetch(weo_fixture("2026-10-13T02:00:00Z", "FY2025/26", "0.010"), query=q)
        other = self.fetch(weo_fixture("2026-04-01", "FY2024/25", "0.010"), query=q)
        self.assertEqual(first.observations[0].status, "projected")
        self.assertEqual(first.observations[0].period_end, date(2027, 3, 31))
        self.assertEqual(other.observations[0].status, "estimate")
        self.assertEqual(other.observations[0].publication_precision, "date")
        self.assertNotEqual(first.observations[0].slot, other.observations[0].slot)
        self.assertEqual((other.manifest.revisions, other.manifest.repeats), (0, 0))

    def test_schema_changed_oecd_structure(self):
        q = make_query("oecd", "leading_indicator", "USA", "2025-01-01", "2025-01-31")
        result = self.fetch(reply(b'<root><Dataflow version="unexpected"/></root>'), query=q)
        self.assertEqual(result.manifest.state, "failed")
        self.assertEqual(len(result.manifest.retrievals), 1)

    def test_no_secrets_in_error_manifest(self):
        client = self.client("wdi", [TimeoutError("api_key=test-marker")])
        result = execute(self.catalogue, make_query(), archive=self.archive, client=client)
        self.assertEqual(result.manifest.state, "failed")
        self.assertNotIn("test-marker", (result.path / "manifest.json").read_text())

    def test_rbi_synthetic_local_extract_only(self):
        reg = self.catalogue.entries["rbi.IND.repo_week_end"]
        q = make_query("rbi", "repo_week_end", start="2026-12-18", end="2026-12-18")
        cells = [
            reg.source_url,
            reg.release_metadata,
            reg.provider_dataset,
            reg.indicator,
            "2026-12-18",
            "%",
            "1.234",
            "published",
        ]
        csv_path = self.root / "synthetic.csv"
        with csv_path.open("w", newline="", encoding="utf8") as f:
            csv.writer(f).writerows([HEADER, cells])
        book = Workbook()
        book.active.title = "RBI"
        book.active.append(HEADER)
        book.active.append(cells)
        xlsx = self.root / "synthetic.xlsx"
        book.save(xlsx)
        for path in (csv_path, xlsx):
            result = execute(self.catalogue, q, archive=self.archive, local_file=path)
            self.assertEqual(result.observations[0].value_native, "1.234")
            self.assertIsNone(result.manifest.retrievals[0].status)
        book.active["G2"] = "=1+1"
        book.save(xlsx)
        invalid = execute(self.catalogue, q, archive=self.archive, local_file=xlsx)
        self.assertEqual(invalid.manifest.state, "failed")
        csv_path.write_text("wrong,headers", encoding="utf8")
        self.assertEqual(
            execute(self.catalogue, q, archive=self.archive, local_file=csv_path).manifest.state, "failed"
        )
