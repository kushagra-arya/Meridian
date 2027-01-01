"""Offline compiler for approved local JSON only. The web process loads a pinned projection."""

import platform
import re
from importlib.metadata import version
from pathlib import Path
from statistics import fmean

from meridian.backfill.archive import atomic, read, save, writer
from meridian.ingest.contracts import check, digest, identity, shift_month
from meridian.models.forecast import engine as forecast
from meridian.models.nowcast import engine as nowcast
from meridian.models.nowcast.contracts import MODELS, Artifact, Evaluation, Nowcast
from meridian.models.scenarios.contracts import Result
from meridian.models.scenarios.engine import Engine as ScenarioEngine
from meridian.models.scenarios.model import bootstrap
from meridian.warehouse.build import resolve, verify

from .contracts import (
    EvaluationBand,
    Model,
    Origin,
    PredictionRecord,
    Registry,
    ScenarioState,
    Window,
    metrics,
)

ROOT = Path("data/service")
POINTER = ROOT / "CURRENT.json"
HEX = re.compile("[0-9a-f]{64}")


def checked(path, root):
    check(
        path.is_file()
        and not path.is_symlink()
        and path.resolve().is_relative_to(root.resolve())
        and path.stat().st_size <= 32_000_000,
        "untrusted artifact",
    )
    return path.read_bytes()


def paths(root, kind):
    check(not root.is_symlink() and root.resolve().is_relative_to(Path("data/models").resolve()))
    for path in sorted((root / kind).glob("*.json")):
        check(HEX.fullmatch(path.stem), "unexpected artifact name")
        yield path.stem, digest(checked(path, root))


def pinned_bundle(name, key):
    check(name in ("structure", "inflation") and HEX.fullmatch(key))
    import json

    result = json.loads(checked(Path("data/models") / name / (key + ".json"), Path("data/models")))
    check(identity(result) == key, "analytical bundle changed")
    return result


def dependencies(*names):
    return {"python": platform.python_version(), **{n: version(n) for n in names}}


def period(dates):
    return Window(start=min(dates), end=max(dates), n=len(dates))


class Compiler:
    def __init__(self, sid):
        self.sid = sid
        self.models = {}
        self.rows = {}
        self.issues = []
        self.bundles = {}

    def add(self, rows, baseline, *, windows=None, **fields):
        spans = {
            s: period([r.cutoff for r in rows if r.split == s]) for s in sorted({r.split for r in rows})
        }
        test = [r for r in rows if r.split == "test"]
        key = identity(
            fields["evaluation_id"],
            fields["task"],
            fields["family"],
            fields.get("stage"),
            fields.get("horizon"),
            fields["target"],
        )
        check(key not in self.models)
        self.models[key] = Model(
            model_id=key,
            snapshot_id=self.sid,
            windows={**spans, **(windows or {})},
            scores=metrics(test, baseline),
            **fields,
        )
        self.rows[key] = tuple(rows)
        return key

    def monthly(self):
        root = forecast.ROOT
        loaded = {}
        for kind in ("studies", "fits", "issues"):
            loaded[kind] = {k: (forecast.load(root, kind, k), sha) for k, sha in paths(root, kind)}
        issues = {}
        for issue, sha in loaded["issues"].values():
            state, fsha = loaded["fits"][issue.artifact_id]
            study = loaded["studies"][issue.study_id][0]
            check(
                state.study_id == issue.study_id
                and state.fitted.method == issue.champion == study.champion
                and state.horizon == issue.horizon == study.horizon
                and issue.name == state.name == study.registry.name
            )
            issues.setdefault(issue.study_id, []).append((issue, sha, state, fsha))
        studies = sorted(loaded["studies"].items(), key=lambda v: v[1][0].created_at, reverse=True)
        used = set()
        for eid, (s, sha) in studies:
            r = s.registry
            if r.snapshot_id != self.sid:
                continue
            current = (r.name, s.horizon) not in used
            used.add((r.name, s.horizon))
            linked = sorted(issues.get(eid, []), key=lambda x: x[0].timestamp, reverse=True)
            for family in s.selection:
                chosen = family == s.champion
                points = []
                artifacts = {eid: sha}
                last = s.rows[-1]
                for f in s.rows:
                    p = f.predictions[family]
                    bounds = []
                    if chosen and f.split == "test":
                        for band in s.calibration:
                            pair = band.bounds(p, rate=r.transform == "level")
                            if pair:
                                bounds.append(
                                    EvaluationBand(
                                        level=band.level, lower=pair[0], upper=pair[1], n=band.n
                                    )
                                )
                    points.append(
                        Origin(
                            cutoff=f.origin,
                            target_period=f.target,
                            training_end=f.last_known,
                            n_train=f.training_pairs
                            if family in ("lightgbm", "elastic_net")
                            else f.known_n,
                            split=f.split,
                            prediction=p,
                            actual=f.actual,
                            error=p - f.actual,
                            reference=f.predictions["persistence"],
                            intervals=bounds,
                        )
                    )
                check(
                    abs(
                        fmean(abs(o.error) for o in points if o.split == "test") - s.results[family].mae
                    )
                    < 1e-8
                )
                notes = list(r.warnings)
                operational = "unsupported"
                if chosen:
                    for issue, ish, state, fsh in linked:
                        artifacts.update({issue.forecast_id: ish, state.artifact_id: fsh})
                    operational = "ready" if linked else "missing"
                    if not linked:
                        notes.append("No issued forecast. Check continuity and availability.")
                        recent = [
                            str(t)[:7] for t in r.missing if t >= shift_month(r.end, 1 - r.recent)
                        ]
                        if recent:
                            notes.append(
                                f"{r.name} requires {r.recent} consecutive observations. Missing "
                                + ", ".join(recent)
                            )
                    elif (s.results[family].skill or 0) < 0:
                        operational = "experimental"
                        notes.append("Lost to persistence on the test window.")
                live = linked[0][0] if linked and chosen else None
                role = (
                    "selected"
                    if chosen
                    else "baseline"
                    if family in ("mean", "persistence", "seasonal_naive")
                    else "challenger"
                )
                params = s.parameters.get(family, {})
                if family == "ets":
                    params = {"alpha_grid": s.parameters["ets_alphas"]}
                if live:
                    params = linked[0][2].fitted.params
                terms = {
                    "mean": ("expanding_mean",),
                    "seasonal_naive": ("target_lag12",),
                    "persistence": ("last",),
                    "ets": ("smoothed_level",),
                }.get(family, s.terms)
                key = self.add(
                    points,
                    s.results["persistence"].mae,
                    task="monthly",
                    target=r.name,
                    country=r.country,
                    family=family,
                    role=role,
                    active=current,
                    version=s.version,
                    status="experimental" if operational == "experimental" else "ready",
                    inference_status=operational if current else "stale",
                    evaluation_id=eid,
                    horizon=s.horizon,
                    definition=f"{r.series_id} {r.transform} latest revised, change direction",
                    basis="pseudo_real_time",
                    unit=r.unit,
                    parameters={"settings": params, "seed": s.seed},
                    features=terms,
                    dependencies=s.libraries,
                    dependency_basis="recorded",
                    implementation_hash=s.implementation_hash,
                    feature_hash=s.spec_hash,
                    training_cutoff=live.cutoff if live else last.origin,
                    training_start=r.start,
                    training_end=live.training_end if live else last.last_known,
                    artifacts=artifacts,
                    warnings=notes,
                )
                if chosen:
                    for issue, *_ in linked:
                        self.issues.append(
                            PredictionRecord(
                                model_id=key,
                                kind="monthly_issue",
                                status=operational if current else "stale",
                                snapshot_id=self.sid,
                                cutoff=issue.cutoff,
                                recorded_at=issue.timestamp,
                                result=issue,
                            )
                        )

    def quarterly(self):
        root = nowcast.ROOT

        def load_group(folder, cls):
            return {k: (nowcast._load(root, folder, k, cls), sha) for k, sha in paths(root, folder)}

        fits = load_group("artifacts", Artifact)
        runs = load_group("runs", Nowcast)
        scored = load_group("scores", Evaluation)
        group = {
            (
                a.training_hash,
                a.stage,
                a.fit.method,
                a.implementation_hash,
                a.configuration_hash,
                a.training_cutoff,
            ): k
            for k, (a, _) in fits.items()
        }
        import json

        for eid, sha in paths(root, "evaluations"):
            raw = json.loads((root / "evaluations" / (eid + ".json")).read_bytes())
            check(identity(raw) == eid)
            evaluations = [Evaluation.model_validate(x) for x in raw]
            if any(runs[x.run_id][0].snapshot_id != self.sid for x in evaluations):
                continue
            for stage in (1, 2, 3):
                subset = [v for v in evaluations if v.stage == stage]
                for family in MODELS:
                    points = []
                    checks = {eid: sha}
                    for v in subset:
                        run, rhash = runs[v.run_id]
                        check(
                            scored[v.run_id][0] == v
                            and run.point == v.estimates["ridge"]
                            and run.cutoff == v.cutoff
                            and run.quarter == v.actual.quarter
                        )
                        primary = fits[run.artifact_id][0]
                        fid = group[
                            primary.training_hash,
                            stage,
                            family,
                            primary.implementation_hash,
                            primary.configuration_hash,
                            primary.training_cutoff,
                        ]
                        artifact, ahash = fits[fid]
                        checks[fid] = ahash
                        checks[run.run_id] = rhash
                        p = v.estimates[family]
                        points.append(
                            Origin(
                                cutoff=v.cutoff,
                                target_period=v.actual.quarter,
                                training_end=artifact.last_quarter,
                                n_train=v.training_n,
                                split="test" if v.split == "holdout" else "development",
                                actual=v.actual.value,
                                prediction=p,
                                error=p - v.actual.value,
                                reference=0,
                                fit_id=fid,
                                run_id=run.run_id,
                                published=v.actual.publication,
                                intervals=[
                                    EvaluationBand(
                                        level=b.nominal, lower=b.lower, upper=b.upper, n=b.calibration_n
                                    )
                                    for b in run.intervals
                                    if family == "ridge" and b.lower is not None
                                ],
                            )
                        )
                    chosen = family == "ridge"
                    live = (
                        [
                            (r, h)
                            for r, h in runs.values()
                            if r.stage == stage
                            and r.snapshot_id == self.sid
                            and r.run_id not in scored
                            and r.model_version == artifact.model_version
                            and fits[r.artifact_id][0].configuration_hash == artifact.configuration_hash
                            and fits[r.artifact_id][0].implementation_hash
                            == artifact.implementation_hash
                        ]
                        if chosen
                        else []
                    )
                    for r, h in live:
                        checks[r.run_id] = h
                        checks[r.artifact_id] = fits[r.artifact_id][1]
                    base = fmean(
                        abs(v.estimates["persistence"] - v.actual.value)
                        for v in subset
                        if v.split == "holdout"
                    )
                    latest = max(live, key=lambda pair: pair[0].cutoff)[0] if live else None
                    fitted = fits[latest.artifact_id][0] if live else artifact
                    windows = (
                        {"calibration": period(list(latest.calibration_quarters))}
                        if latest and latest.calibration_quarters
                        else {}
                    )
                    key = self.add(
                        points,
                        base,
                        windows=windows,
                        task="nowcast",
                        country="USA",
                        target="real_gdp_yoy",
                        family=family,
                        stage=stage,
                        version=artifact.model_version,
                        role="primary"
                        if chosen
                        else "baseline"
                        if family in ("average", "persistence")
                        else "challenger",
                        active=True,
                        status="experimental",
                        inference_status="experimental" if live else "unsupported",
                        evaluation_id=eid,
                        definition="GDPC1 same-vintage first release YoY, sign direction",
                        basis="verified_alfred_replay",
                        unit="%",
                        parameters=fitted.fit.model_dump(),
                        features=fitted.fit.names,
                        dependencies=dependencies("pydantic"),
                        dependency_basis="local environment at indexing, original runtime unrecorded",
                        implementation_hash=fitted.implementation_hash,
                        feature_hash=fitted.configuration_hash,
                        training_cutoff=fitted.training_cutoff,
                        training_start=fitted.first_quarter,
                        training_end=fitted.last_quarter,
                        artifacts=checks,
                        warnings=[
                            "Retrospective reconstruction. Calibration uses earlier released stage errors only.",
                            "Small positive-growth sample. No evidence for recession accuracy.",
                        ],
                    )
                    for r, _ in live:
                        self.issues.append(
                            PredictionRecord(
                                model_id=key,
                                kind="retrospective_nowcast",
                                status="experimental",
                                snapshot_id=self.sid,
                                cutoff=r.cutoff,
                                recorded_at=r.recorded_at,
                                result=r,
                            )
                        )

    def scenarios(self):
        # Registration does not repeat estimation when the approved snapshot and design are frozen.
        if POINTER.is_file():
            import yaml

            previous = load_registry(read(POINTER)["registry_id"])
            if (
                previous.snapshot_id == self.sid
                and previous.scenario
                and previous.scenario.short_noise
                and previous.scenario.configuration
                == yaml.safe_load(Path("config/scenarios.yaml").read_bytes())
            ):
                for k, m in previous.models.items():
                    if m.task == "scenario":
                        for rid, h in m.artifacts.items():
                            check(
                                digest(
                                    checked(
                                        Path("data/models/scenarios/outputs") / (rid + ".json"),
                                        Path("data/models"),
                                    )
                                )
                                == h
                            )
                        self.models[k] = m
                        self.rows[k] = previous.history[k]
                return previous.scenario
        engine = ScenarioEngine()
        if engine.reason or engine.archive.snapshot != self.sid:
            return None
        candidates = []
        for k, sha in paths(engine.root, "outputs"):
            obj = read(engine.root / "outputs" / (k + ".json"))
            check(obj["id"] == k and obj["checksum"] == identity(obj["payload"]))
            r = Result.model_validate(obj["payload"])
            if r.model_id == engine.model_id and len(r.steps) == 4:
                candidates.append((r, sha))
        if not candidates:
            return None
        r, sha = max(candidates, key=lambda p: p[0].recorded_at)
        check(r.estimate == engine.estimate and r.snapshot_id == self.sid)
        cfg = engine.archive.cfg
        for h in range(1, 5):
            trials = [t for t in engine.trials if t.horizon == h]
            ref = engine.scores[h - 1].persistence_mae
            for family in ("flat_path_ridge", "persistence"):
                points = []
                for trial in trials:
                    x = trial.baseline
                    p = x.point if family == "flat_path_ridge" else trial.persistence
                    points.append(
                        Origin(
                            cutoff=trial.cutoff,
                            target_period=trial.quarter,
                            training_end=trial.estimate.last_target,
                            n_train=trial.estimate.n,
                            split="test",
                            prediction=p,
                            actual=trial.actual,
                            error=p - trial.actual,
                            reference=trial.persistence,
                            intervals=[
                                EvaluationBand(
                                    level=n,
                                    lower=getattr(x, "lower" + str(n)),
                                    upper=getattr(x, "upper" + str(n)),
                                    n=trial.estimate.n,
                                )
                                for n in (80, 95)
                            ]
                            if family == "flat_path_ridge"
                            else [],
                        )
                    )
                self.add(
                    points,
                    ref,
                    task="scenario",
                    country="USA",
                    target="real_gdp_yoy",
                    family=family,
                    active=True,
                    role="conditional" if family == "flat_path_ridge" else "baseline",
                    horizon=h,
                    version=r.model_version,
                    status="experimental",
                    inference_status="experimental" if family == "flat_path_ridge" else "unsupported",
                    evaluation_id=r.model_id,
                    definition="Quarter after bridge, GDP YoY revised, change direction",
                    basis="pseudo_real_time",
                    unit="%",
                    parameters=r.estimate.model_dump(mode="json")
                    if family == "flat_path_ridge"
                    else {},
                    features=("prior_gdp", "payroll_yoy", "funds")
                    if family == "flat_path_ridge"
                    else ("prior_gdp",),
                    dependencies=dependencies("numpy", "statsmodels"),
                    dependency_basis="recomputed offline",
                    implementation_hash=r.model_id,
                    feature_hash=identity(cfg),
                    training_cutoff=r.cutoff,
                    training_start=r.estimate.first_target,
                    training_end=r.estimate.last_target,
                    artifacts={r.run_id: sha},
                    warnings=r.warnings,
                )
        b, noise = bootstrap(engine.panel, engine.estimate, cfg["bootstrap"], 4)
        # The final-quarter bridge plus four steps needs two blocks, shorter paths draw one.
        check(cfg["bootstrap"]["block"] == 4)
        _, short_noise = bootstrap(engine.panel, engine.estimate, cfg["bootstrap"], 3)
        return ScenarioState(
            reference=r,
            quarters=engine.panel.quarters,
            levels=engine.panel.levels.tolist(),
            anchor=engine.panel.anchor,
            coefficients=b.tolist(),
            noise=noise.tolist(),
            short_noise=short_noise.tolist(),
            configuration=cfg,
        )

    def compile(self):
        self.monthly()
        self.quarterly()
        for name, report in (
            ("structure", "10_regimes_and_breaks"),
            ("inflation", "11_inflation_decomposition"),
        ):
            text = Path(f"reports/{report}.md").read_text(encoding="utf8")
            key = re.search(r"data/models/" + name + r"/([a-f0-9]{64})\.json", text)[1]
            pinned_bundle(name, key)
            self.bundles[name] = key
        scenario = self.scenarios()
        return Registry(
            snapshot_id=self.sid,
            scenario=scenario,
            models=self.models,
            history=self.rows,
            predictions=self.issues,
            study_hashes=self.bundles,
        )


def publish():
    with writer(ROOT):
        _, meta = verify()
        catalog = Compiler(meta["snapshot_id"]).compile()
        payload = catalog.model_dump_json().encode()
        key = digest(payload)
        path = ROOT / "registries" / (key + ".json")
        if not path.exists():
            atomic(path, payload)
        check(
            load_registry(key).model_dump(mode="json") == catalog.model_dump(mode="json")
            and resolve()[1]["snapshot_id"] == catalog.snapshot_id,
            "registry round-trip or snapshot mismatch",
        )
        save(POINTER, {"registry_id": key})
    return {"registry": key, "models": len(catalog.models), "outputs": len(catalog.predictions)}


def load_registry(key):
    check(HEX.fullmatch(key))
    raw = checked(ROOT / "registries" / (key + ".json"), ROOT)
    check(digest(raw) == key, "registry checksum mismatch")
    return Registry.model_validate_json(raw)
