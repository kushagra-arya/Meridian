"""Representative real UI payload checks against the pinned archive, with local timings."""

import argparse
import json
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

from meridian.ingest.contracts import check, digest
from meridian.ingest.storage import inspect_run
from meridian.service.registry import POINTER, load_registry
from meridian.warehouse.archive import reconcile_raw
from meridian.warehouse.build import verify
from meridian.warehouse.catalog import connect


def audit(port):
    folder, manifest = verify()
    snapshot = manifest["snapshot_id"]
    registry = load_registry(json.loads(POINTER.read_bytes())["registry_id"])

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{port}/research", timeout=30, trust_env=False) as client,
        connect(folder) as db,
    ):
        timings = {}

        def query(endpoint, **filters):
            start = perf_counter()
            response = client.get(endpoint, params=filters)
            response.raise_for_status()
            timings.setdefault(endpoint, []).append((perf_counter() - start, len(response.content)))
            body = response.json()
            check(body["snapshot_id"] == snapshot and "x-meridian-generation" in response.headers)
            return body["data"]

        def source(row):
            ref, sha = db.execute(
                "select manifest_path,manifest_hash from ingestion_runs where run_id=?", [row["run_id"]]
            ).fetchone()
            path = Path(manifest["input_root"]) / ref
            check(digest(path.read_bytes()) == sha)
            run, definition, rows = inspect_run(path.parent)
            count = reconcile_raw(path.parent, run, definition, rows)
            check(count and any(
                v.raw_payload_id == row["raw_payload_id"] and v.value_native == row["value_native"]
                and str(v.period_start) == row["period_start"] for v in rows
            ))
            return definition.provider_series_id

        def at(sid, day, **options):
            result = query("observations", country=sid.split(".")[1], series_id=sid,
                           start=day, end=day, **options)
            return result["context"]["definition"], result["rows"]

        def value_at(sid, date):
            meta, rows = at(sid, date)
            check(len(rows)==1 and rows[0]["record_class"]=="published")
            return meta, rows[0]

        health=query("status")
        check(health["model_snapshot"] == snapshot == registry.snapshot_id)
        cpi, now = value_at("fred.USA.cpi_headline", "2026-11-01")
        _, prior = value_at("fred.USA.cpi_headline", "2025-11-01")
        check(source(now)==source(prior)==cpi["provider_series_id"]=="CPIAUCNS")
        gd, latest = value_at("fred.USA.real_gdp", "2026-07-01")
        check(source(latest)=="GDPC1" and gd["frequency"]=="Q" and gd["seasonal_adjustment"]=="SAAR")
        _, missing = at("fred.USA.cpi_headline.yoy","2026-10-01")
        check(not missing,"Year-earlier CPI gap was filled")
        overview = query("overview",country="USA")
        headline=overview["fred.USA.cpi_headline"]
        change=next(x for x in headline["changes"] if x["method"]=="yoy")
        expected=(Decimal(now["value"])/Decimal(prior["value"])-1)*100
        check(abs(Decimal(change["value"])-expected)<Decimal("1e-14") and change["unit"]=="%")

        compare=query("comparisons",indicator="cpi_inflation",year=2024)
        ind=next(c["reading"] for p in compare["panels"] for c in p["cells"]
                 if c["context"]["definition"]["country_iso3"]=="IND")
        check(source(ind)=="FP.CPI.TOTL.ZG" and not any(p["rankable"] for p in compare["panels"]))
        outlook=query("outlooks",country="IND",indicator="real_gdp_growth",start_year=2026,end_year=2026)
        weo,=outlook["rows"]
        check(source(weo)=="IND.NGDP_RPCH.A" and weo["record_class"]=="projection"
              and weo["period_start"]=="2026-04-01" and weo["period_end"]=="2027-03-31")
        check(not at("imf.IND.real_gdp_growth","2026-04-01")[1])

        _, before=at("alfred.USA.real_gdp","2026-07-01",as_of="2026-10-28")
        _, after=at("alfred.USA.real_gdp","2026-07-01",as_of="2026-10-29")
        check(not before and source(after[0])=="GDPC1" and after[0]["available_at"]=="2026-10-29")
        issue=query("nowcasts",stage=3)[0]
        check(issue["kind"]=="retrospective_nowcast")
        check(any(p.model_dump(mode="json")==issue for p in registry.predictions))
        prediction=query("forecasts",target="ind_cpi",horizon=6)[0]
        check(any(p.model_dump(mode="json")==prediction for p in registry.predictions))
        point=prediction["result"]
        check(point["cutoff"][:7]=="2026-12" and point["target"]=="2027-06-01"
              and point["range95"] is None and point["unit"]=="%")
        model=registry.models[prediction["model_id"]]
        check(model.basis=="pseudo_real_time")

        inflation=query("inflation/decomposition",country="USA",period="2026-11-01")
        cells=(Decimal(x["contribution_pp"]) for x in inflation["components"])
        check(inflation["status"]=="official_effects_reconciled" and sum(cells)==Decimal("3.677"))
        india=query("inflation/decomposition",country="IND",period="2026-11-01")
        check(india["status"]=="contributions_unavailable")
        weights=db.execute(
            "select sum(weight_percent), bool_and(reference_month_only) from cpi_weights where valid_from=?",
            ["2026-11-01"],
        ).fetchone()
        check(weights==(Decimal("63.21"),True))

        regime=query("regimes")
        current=regime["current"]
        check(current["rule"]=="inflationary_slowdown" and current["probabilities"] is None)
        check(abs(current["gdp"]-float(overview["fred.USA.real_gdp"]["changes"][-1]["value"]))<1e-8)
        breaks=query("breaks",target="ind_cpi")
        check(breaks["mode"]=="retrospective" and breaks["methodology"]["period"]=="2025-01-01")

        pair=query("models",task="nowcast",stage=3)
        ids={x["family"]:x["model_id"] for x in pair}
        match=query("backtests/compare",left=ids["ridge"],right=ids["persistence"])
        origins=[r for r in registry.history[ids["ridge"]] if r.split=="test"]
        check(match["left_metrics"]["n"]==len(origins)==14)
        check(all(p.published>p.cutoff and p.prediction-p.actual==p.error for p in origins))
        check(db.execute("select count(*) from quarantine").fetchone()==(0,))
        check(query("quality",series_id="mospi.IND.cpi_legacy_cfpi")[0]["stale_status"]=="stale")
        sources=query("sources")
        check(any(s["mode"]=="manual" and s["provider"]=="rbi" for s in sources))

        spec=json.loads(Path("config/scenario_examples.json").read_bytes())[2]
        start=perf_counter()
        res=client.post("scenarios",json=spec,headers={"Origin":f"http://127.0.0.1:{port}"})
        res.raise_for_status()
        elapsed_ms=1000*(perf_counter()-start)
        scenario=res.json()["data"]
        tail=scenario["steps"][-1]
        check(scenario["model_id"]==registry.scenario.reference.model_id and scenario["assumptions"])
        check(abs(tail["scenario"]["point"]-tail["baseline"]["point"]-tail["delta_pp"]["point"])<1e-12)
        check(tail["delta_pp"]["lower95"]<0<tail["delta_pp"]["upper95"])

        for _ in range(4):
            query("status")
            query("overview",country="USA")
            query("observations",country="USA",series_id="fred.USA.cpi_headline.yoy",start="2021-12-01")
        print(json.dumps({
            "snapshot":snapshot, "core_audit":"passed", "nowcast":issue["result"]["point"],
            "gdp_saar":latest["value_native"], "cpi_yoy":str(change["value"]), "wdi_ind":ind["value_native"],
            "weo_ind":weo["value_native"], "forecast_ind":point["point"], "us_cpi_effects":"3.677 pp",
            "breaks_primary":sum(v["primary"] for s in breaks["segments"] for v in s["candidates"]),
            "revision_first_release":after[0]["value_native"], "quarantine":0, "scenario_delta":tail["delta_pp"]["point"],
            "scenario_ms":round(elapsed_ms,1), "query_samples":{
                k:{"calls":len(v),"median_ms":round(1000*median(x[0] for x in v),1),
                   "last_json_bytes":v[-1][1]} for k,v in timings.items()
            }
        },indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=3140)
    audit(parser.parse_args().port)
