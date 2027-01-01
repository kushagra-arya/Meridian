"""Local read-only API contracts, real reviewed inputs and isolated failure fixtures."""

import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient
from pypdf import PdfReader

from meridian.service.app import create_app
from meridian.service.batch import due
from meridian.service.registry import POINTER, load_registry
from meridian.service.runtime import Store

BASE = "/api/v1"


class BoundaryTests(TestCase):
    def test_hosted_api_requires_the_configured_bearer_token(self):
        token = "test-token-for-hosted-service-only"
        client = TestClient(create_app(api_token=token))
        for path in ("/health", BASE + "/status", "/openapi.json"):
            result = client.get(path)
            self.assertEqual(result.status_code, 401)
            self.assertEqual(result.headers["www-authenticate"], "Bearer")
            self.assertNotIn(token, result.text)
        self.assertEqual(
            client.get("/openapi.json", headers={"Authorization": "Bearer wrong"}).status_code, 401
        )
        self.assertEqual(
            client.get("/openapi.json", headers={"Authorization": f"Bearer {token}"}).status_code,
            200,
        )

    def test_offline_ineligible_unchanged_target(self):
        self.assertFalse(due("2026-11", "2026-11"))
        self.assertTrue(due("2026-11", "2026-12"))

    def test_no_external_artifacts(self):
        self.assertRaises(ValueError, load_registry, "../arbitrary.joblib")
        with (
            TemporaryDirectory() as tmp,
            patch("meridian.service.registry.ROOT", Path(tmp)),
        ):
            path = Path(tmp) / "registries" / ("b" * 64 + ".json")
            path.parent.mkdir()
            path.write_bytes(b"{}")
            self.assertRaisesRegex(ValueError, "checksum", load_registry, "b" * 64)

    def test_reload_publish_and_failure(self):
        store = Store()
        with (
            patch("meridian.service.runtime.generation", return_value="a") as token,
            patch("meridian.service.runtime.Snapshot") as constructor,
        ):
            initial = store.current()
            self.assertIs(initial, store.current())
            self.assertEqual(constructor.call_count, 1)
            token.return_value = "b"
            constructor.side_effect = ValueError("fake bad snapshot")
            self.assertIs(initial, store.current())
            self.assertTrue(store.reload_failed)
            token.return_value = "c"
            constructor.side_effect = None
            constructor.return_value = constructor.return_value.__class__()
            self.assertIsNot(initial, store.current())
            self.assertFalse(store.reload_failed)

    def test_unavailable_warehouse_no_errors_leaked(self):
        with (
            patch(
                "meridian.service.runtime.Snapshot",
                side_effect=ValueError("private_diagnostic"),
            ),
            TestClient(create_app()) as c,
        ):
            r = c.get("/health")
            self.assertEqual(r.status_code, 503)
            self.assertNotIn("private_diagnostic", r.text)

    def test_schema_matches_live_app(self):
        schema = create_app().openapi()
        self.assertEqual(schema, json.loads(Path("docs/openapi.json").read_bytes()))
        self.assertEqual(
            [p for p, m in schema["paths"].items() if "post" in m],
            [BASE + "/scenarios", BASE + "/reports/brief"],
        )


@skipUnless(
    POINTER.is_file() and Path("data/warehouse/CURRENT.json").is_file(),
    "indexed local snapshot required",
)
class RealService(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = Store()
        cls.c = TestClient(create_app(store=cls.store))
        cls.c.__enter__()
        cls.addClassCleanup(cls.c.__exit__, None, None, None)
        cls.s = cls.store.current()
        cls.reg = cls.s.get_registry()
        cls.spec = json.loads(Path("config/scenario_examples.json").read_bytes())[2]

    def get(self, path, **params):
        res = self.c.get(BASE + path, params=params)
        self.assertEqual(res.status_code, 200, res.text[:140])
        self.assertNotIn("api_key", res.text.lower())
        self.assertNotIn("data/backfill/", res.text)
        self.assertNotIn("Users\\", res.text)
        return res.json()

    def test_discovery_health_and_runs(self):
        self.assertEqual(self.c.get("/health").status_code, 200)
        status = self.get("/status")
        self.assertEqual(status["status"], "partial")
        self.assertIsNotNone(status["data"]["last_refresh"])
        self.assertEqual(
            [r["iso3"] for r in self.get("/countries")["data"]], ["USA", "IND"]
        )
        self.assertIn("real_gdp", self.get("/indicators", country="USA")["data"])
        self.assertEqual(
            self.get("/series", country="USA", frequency="Q", limit=1)["next_offset"], 1
        )
        self.assertEqual(
            self.get("/runs", kind="collection", limit=1)["data"][0]["kind"],
            "collection",
        )
        self.assertIn(
            "rbi",
            [
                r["provider"]
                for r in self.get("/sources")["data"]
                if r["mode"] == "manual"
            ],
        )
        self.assertEqual(self.get("/quality", source="imf")["total"], 8)

    def test_active_scope(self):
        group = {"USA", "IND"}
        for rows in (self.s.db.catalogue(), self.s.quality):
            self.assertEqual({r.country_iso3 for r in rows}, group)
        self.assertLessEqual(set(self.s.inflation_history), group)
        self.assertLessEqual(set(self.s.pit.by_series), set(self.s.coverage))
        for path in ("overview", "series", "inflation/history", "models"):
            self.assertEqual(
                self.c.get(BASE + "/" + path, params={"country": "DEU"}).status_code,
                422,
            )
        self.assertEqual(
            self.get("/comparisons", indicator="real_gdp_growth", year=2024)["data"][
                "sample_count"
            ],
            2,
        )
        self.assertEqual(
            self.c.get(
                BASE + "/revisions", params={"series_id": "wdi.DEU.population"}
            ).status_code,
            404,
        )

    def test_pagination_cutoff_and_derived(self):
        args = {"country": "USA", "series_id": "fred.USA.cpi_headline", "limit": 2}
        a = self.get("/observations", **args)
        b = self.get("/observations", offset=a["next_offset"], **args)
        self.assertLess(
            a["data"]["rows"][-1]["period_start"], b["data"]["rows"][0]["period_start"]
        )
        self.assertEqual(a["total"], 323)
        self.assertEqual(
            self.get("/observations", **args, as_of="2024-12-31")["status"], "missing"
        )
        yoy = self.get("/observations", **args, transformation="yoy")
        self.assertEqual(yoy["data"]["context"]["definition"]["canonical_unit"], "%")
        self.assertEqual(len(yoy["data"]["rows"][0]["parent_ids"]), 2)
        self.assertEqual(
            self.get(
                "/observations", country="IND", series_id="mospi.IND.cpi_legacy_cfpi"
            )["status"],
            "stale",
        )

    def test_release_vintages_and_estimates(self):
        sid = "alfred.USA.real_gdp"
        args = {"country": "USA", "series_id": sid, "start": "2026-07-01"}
        self.assertFalse(
            self.get("/observations", **args, as_of="2026-10-28")["data"]["rows"]
        )
        r = self.get("/observations", **args, as_of="2026-10-29")["data"]["rows"][0]
        self.assertEqual(r["availability_basis"], "verified_historical_vintage")
        self.assertAlmostEqual(float(r["value"]), 24611.077)
        self.assertTrue(self.get("/revisions", series_id=sid)["total"])
        outlook = self.get(
            "/outlooks",
            country="IND",
            indicator="real_gdp_growth",
            start_year=2026,
            end_year=2026,
        )
        self.assertEqual(outlook["data"]["rows"][0]["record_class"], "projection")
        self.assertEqual(
            self.get(
                "/observations",
                country="IND",
                series_id="imf.IND.real_gdp_growth",
                start="2026-04-01",
            )["total"],
            0,
        )
        self.assertEqual(
            self.get(
                "/observations",
                country="USA",
                series_id="wdi.USA.unemployment_ilo",
                limit=1,
            )["data"]["rows"][0]["record_class"],
            "estimate",
        )

    def test_invalid_inputs_and_safe_errors(self):
        for path, args in [
            (
                "/observations",
                {"country": "USA", "series_id": "x' UNION SELECT secret_x--"},
            ),
            ("/series", {"sql": "secret_x"}),
            ("/series", {"limit": 201}),
            ("/series", {"offset": -1}),
            ("/overview", {"country": "xx"}),
            (
                "/observations",
                {
                    "country": "USA",
                    "series_id": "fred.USA.cpi_headline",
                    "as_of": "2026-12-01T00:00:00",
                },
            ),
            ("/backtests", {"model_id": "../private"}),
        ]:
            res = self.c.get(BASE + path, params=args)
            self.assertEqual(res.status_code, 422, path)
            self.assertNotIn("secret_x", res.text)
        with patch.object(self.s.db, "overview", side_effect=RuntimeError("secret_x")):
            r = self.c.get(BASE + "/overview?country=USA")
            self.assertEqual(r.status_code, 500)
            self.assertNotIn("secret_x", r.text)

    def test_comparison_safety(self):
        args = {"indicator": "general_gov_gross_debt", "year": 2024}
        r = self.get("/comparisons", **args)
        self.assertEqual(len(r["data"]["panels"]), 2)
        self.assertEqual(
            self.c.get(
                BASE + "/comparisons", params={**args, "require_comparable": True}
            ).status_code,
            409,
        )
        self.assertIn("fred.USA.real_gdp", self.get("/overview", country="USA")["data"])

    def test_models_and_issues(self):
        now = self.get("/nowcasts", stage=3)
        self.assertEqual(now["data"][0]["kind"], "retrospective_nowcast")
        self.assertEqual(now["data"][0]["result"]["intervals"][1]["nominal"], 95)
        self.assertEqual(self.get("/nowcasts", country="IND")["status"], "unsupported")
        self.assertEqual(self.get("/forecasts", target="usa_cpi")["status"], "missing")
        self.assertEqual(
            self.get("/forecasts", target="usa_unemployment")["status"], "experimental"
        )
        ind = self.get("/forecasts", target="ind_cpi", horizon=6)["data"][0]
        self.assertIsNone(ind["result"]["range95"])
        self.assertEqual(
            self.get("/models/detail", model_id=ind["model_id"])["data"]["basis"],
            "pseudo_real_time",
        )
        self.assertGreater(
            self.get("/models", history=True)["total"], self.get("/models")["total"]
        )

    def test_matched_residuals_and_mismatch(self):
        models = self.get("/models", task="nowcast", stage=3)["data"]
        m = {x["family"]: x["model_id"] for x in models}
        rows = self.get("/backtests", model_id=m["ridge"], split="test")
        self.assertEqual(rows["total"], 14)
        for r in rows["data"]:
            self.assertAlmostEqual(r["prediction"] - r["actual"], r["error"])
            self.assertEqual(r["kind"], "retrospective_backtest")
        match = self.get("/backtests/compare", left=m["ridge"], right=m["persistence"])[
            "data"
        ]
        self.assertEqual(match["left_metrics"]["n"], 14)
        self.assertGreater(match["left_metrics"]["intervals"]["80"]["n"], 0)
        other = self.get("/models", task="nowcast", stage=2)["data"][0]["model_id"]
        self.assertEqual(
            self.c.get(
                BASE + "/backtests/compare", params={"left": m["ridge"], "right": other}
            ).status_code,
            409,
        )

    def test_analysis_statuses(self):
        self.assertIsNone(self.get("/regimes")["data"]["current"]["probabilities"])
        self.assertEqual(self.get("/regimes", country="IND")["status"], "unsupported")
        self.assertEqual(
            self.get("/breaks", target="ind_cpi")["data"]["mode"], "retrospective"
        )
        self.assertEqual(
            self.get("/inflation/decomposition", country="IND")["data"]["status"],
            "contributions_unavailable",
        )
        self.assertEqual(
            self.get("/inflation/decomposition", country="USA")["status"], "ready"
        )

    @skipUnless(
        Path("data/coverage/inflation/CURRENT.json").is_file(),
        "local provider history supplement",
    )
    def test_inflation_history_keeps_cpi_baskets_and_source_coverage(self):
        india = self.get("/inflation/history", country="IND")["data"]
        self.assertEqual(len(india), 12)
        self.assertTrue(
            all(
                len(row["points"]) == (10 if row["code"] == "10" else 11)
                for row in india
            )
        )
        education = next(row for row in india if row["code"] == "10")
        self.assertEqual(
            education["conflicts"],
            [{"period": "2026-11-01", "value": "3.86", "release_value": "4.28"}],
        )
        latest = {row["code"]: row["points"][-1]["value"] for row in india}
        self.assertEqual(latest["01"], "8.64")
        self.assertEqual(latest["07"], "5.98")

    def test_scenarios_bounded_cached_and_read_only(self):
        path = BASE + "/scenarios"
        self.assertEqual(
            self.c.post(path, json={**self.spec, "economy": "IND"}).json()["status"],
            "unsupported",
        )
        self.assertEqual(
            self.c.post(path, json={**self.spec, "values": [99999]}).status_code, 422
        )
        self.assertEqual(
            self.c.post(path, json={**self.spec, "filename": "secret_x"}).status_code,
            422,
        )
        self.assertEqual(
            self.c.post(path, json={"payload": "x" * 5000}).status_code, 413
        )
        before = self.s.simulate.cache_info()
        with patch(
            "meridian.models.scenarios.engine.Engine.run",
            side_effect=AssertionError("write"),
        ):
            r = self.c.post(path, json=self.spec).json()
            self.assertEqual(r, self.c.post(path, json=self.spec).json())
        self.assertEqual(r["status"], "experimental")
        self.assertAlmostEqual(
            r["data"]["steps"][-1]["delta_pp"]["point"], 0.0091198357273
        )
        self.assertGreater(self.s.simulate.cache_info().hits, before.hits)
        with patch.object(self.store.limiter, "maximum", 0):
            self.assertEqual(self.c.post(path, json=self.spec).status_code, 429)

    def test_power_preserves_real_index_gaps_and_endpoints(self):
        for c, expected in (("USA", 82.712772289), ("IND", 79.50738024)):
            body = self.get(
                "/inflation/purchasing-power", country=c, end="2026-11-01", years=5
            )
            slots = body["data"]["months"]
            self.assertEqual(len(slots), 61)
            self.assertEqual(slots[0]["buying_power"], 100)
            self.assertAlmostEqual(slots[-1]["buying_power"], expected)
            self.assertAlmostEqual(
                slots[-1]["buying_power"] * body["data"]["basket_cost"], 10000
            )
            if c == "USA":
                self.assertIsNone(
                    next(x for x in slots if x["period"] == "2025-10-01")[
                        "buying_power"
                    ]
                )
        for year, end in ((2, "2026-11-01"), (1, "2026-11-13"), (5, "2099-11-01")):
            response = self.c.get(
                BASE + "/inflation/purchasing-power",
                params={"country": "IND", "years": year, "end": end},
            )
            self.assertEqual(response.status_code, 422)

    def test_perspective_evidence_and_bounds(self):
        for country in ("USA", "IND"):
            panel = self.get(
                "/perspectives", country=country, years=3, balance_shift=0
            )["data"]
            self.assertEqual(panel["country"], country)
            self.assertEqual(len(panel["budget"]["months"]), 37)
            self.assertTrue(
                all(row["first"] == row["second"] for row in panel["debt"]["years"])
            )
            self.assertIn("WEO", panel["debt"]["edition"])
            self.assertEqual(panel["industry"][-1]["period"], "2026-07-01")
            self.assertAlmostEqual(
                panel["industry"][-1]["second"],
                1.36148 if country == "USA" else 7.13259,
                places=4,
            )
            self.assertEqual(panel["per_person"][-1]["period"], "2025-01-01")
            if country == "IND":
                self.assertEqual(panel["debt"]["freshness"], "stale")
                self.assertEqual(panel["debt"]["years"][0]["period"], "2024-04-01")
        for params in (
            {"country": "DEU"},
            {"years": 4},
            {"spending": 500},
            {"balance_shift": 6},
        ):
            self.assertEqual(
                self.c.get(
                    BASE + "/perspectives", params={"country": "IND", **params}
                ).status_code,
                422,
            )

    def test_brief_is_scoped_and_compares_like_units(self):
        for scope in ("USA", "IND", "both"):
            payload = {
                "snapshot_id": self.s.sid,
                "registry_id": self.s.registry_id,
                "scope": scope,
            }
            if scope == "USA":
                payload["scenario"] = self.spec
                payload["perspectives"] = {"USA": {"pay_raise": 7.25, "spending": 91}}
            response = self.c.post(BASE + "/reports/brief", json=payload)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["content-type"], "application/pdf")
            self.assertEqual(
                response.headers["content-disposition"],
                f'attachment; filename="Meridian-{scope}.pdf"',
            )
            pdf = PdfReader(io.BytesIO(response.content))
            pages = [p.extract_text() for p in pdf.pages]
            self.assertTrue(
                all(
                    any(line.startswith("MERIDIAN") for line in page.splitlines())
                    for page in pages
                )
            )
            report = " ".join(pages)
            self.assertNotIn(self.s.day.isoformat(), report)
            self.assertNotIn(self.s.day.strftime("%d %B %Y").upper(), report.upper())
            self.assertNotIn(self.s.day.isoformat(), str(pdf.metadata))
            self.assertNotIn(self.s.sid, report)
            self.assertNotIn(self.s.registry_id, report)
            self.assertNotRegex(report, r"(?i)\b(local|snapshot|registry)\b")
            self.assertIn("Definitions and sources", pages[-1])
            self.assertIn("Household and government budgets", report)
            self.assertIn("Growth across the economy", report)
            self.assertEqual(
                "7.25% annual pay change" in " ".join(report.split()), scope == "USA"
            )
            self.assertNotIn("api_key", report)
            self.assertEqual("Changing one assumption" in report, scope == "USA")
            self.assertEqual("Two economies in context" in report, scope == "both")
            self.assertEqual("Before the first GDP release" in report, scope != "IND")
            self.assertEqual("India consumer price inflation" in report, scope != "USA")
            if scope != "USA":
                self.assertIn("last available observation is 6.17%", report)
                self.assertNotIn("110.43%", report)
            if scope != "IND":
                self.assertIn("last available observation is 1.84%", report)
                self.assertNotIn("102.29%", report)

    def test_brief_rejects_mixed_snapshots_and_incompatible_scenario(self):
        payload = {
            "scope": "IND",
            "snapshot_id": self.s.sid,
            "registry_id": self.s.registry_id,
        }
        for patch_data, expected in (
            ({"scope": "xxx"}, 422),
            ({"file": "x"}, 422),
            ({"scenario": self.spec}, 422),
            ({"snapshot_id": "e" * 64}, 409),
            ({"registry_id": "e" * 64}, 409),
        ):
            self.assertEqual(
                self.c.post(
                    BASE + "/reports/brief", json={**payload, **patch_data}
                ).status_code,
                expected,
            )

    def test_cors_and_exports(self):
        path = BASE + "/exports/coverage"
        res = self.c.get(path + "?limit=3", headers={"Origin": "https://example.com"})
        self.assertNotIn("access-control-allow-origin", res.headers)
        self.assertEqual(len(list(csv.DictReader(io.StringIO(res.text)))), 3)
        self.assertEqual(self.c.get(path + "?limit=201").status_code, 422)
        self.assertEqual(self.c.get(BASE + "/exports/raw").status_code, 422)
        self.assertIn(
            "meridian-metrics.csv",
            self.c.get(BASE + "/exports/metrics").headers["content-disposition"],
        )
        dev = TestClient(create_app(development=True, store=self.store))
        self.assertEqual(
            dev.get("/health", headers={"Origin": "http://localhost:5173"}).headers[
                "access-control-allow-origin"
            ],
            "http://localhost:5173",
        )

    def test_failed_update_retains_last_good_outputs(self):
        self.s.errors.append("batch_failed")
        try:
            r = self.get("/forecasts", target="ind_cpi")
            self.assertEqual(r["status"], "stale")
            self.assertTrue(r["data"][0]["recorded_at"])
        finally:
            self.s.errors.remove("batch_failed")
