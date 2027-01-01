"""Walk-forward replay, content-addressed fits and immutable local inference receipts."""

from datetime import date
from pathlib import Path

from pydantic import TypeAdapter

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import Digest, check, digest, identity, now

from .bridge import predict, train
from .contracts import MODELS, Artifact, Evaluation, Nowcast, Unavailable
from .metrics import bands, prior_errors, score
from .panel import VERSION, Panel, start_of_quarter

ROOT = Path("data/models/nowcast")


def _store(root, category, key, record):
    path = root / category / (key + ".json")
    content = record.model_dump(mode="json")
    with writer(root):
        if not path.exists():
            save(path, {"id": key, "payload": content, "checksum": identity(key, content)})
        else:
            old = _load(root, category, key, type(record))
            if isinstance(old, Nowcast):
                content["recorded_at"] = old.model_dump(mode="json")["recorded_at"]
            check(old.model_dump(mode="json") == content, "immutable artifact collision")
            return old
    return record


def _load(root, category, key, schema):
    TypeAdapter(Digest).validate_python(key)
    data = read(root / category / (key + ".json"))
    check(
        key == data["id"] and identity(key, data["payload"]) == data["checksum"],
        "invalid model receipt",
    )
    result = schema.model_validate(data["payload"])
    if isinstance(result, Nowcast):
        check(result.run_id == key)
    return result


def change_between(old, new):
    check(
        old.economy == new.economy and old.quarter == new.quarter and old.cutoff <= new.cutoff,
        "compare ordered runs for the same economic target",
    )
    old_effects = {e.name: e.contribution_pp for e in old.influences}
    new_effects = {e.name: e.contribution_pp for e in new.influences}
    return {
        "from": old.run_id,
        "to": new.run_id,
        "from_date": old.cutoff,
        "to_date": new.cutoff,
        "point_change_pp": new.point - old.point,
        "intercept_change_pp": new.intercept - old.intercept,
        "input_changes": {
            k: (v, new.features.model_dump()[k])
            for k, v in old.features.model_dump().items()
            if v != new.features.model_dump()[k]
        },
        "version_changed": old.model_version != new.model_version,
        "stage_changed": old.stage != new.stage,
        "fit_changed": old.artifact_id != new.artifact_id,
        "model_versions": (old.model_version, new.model_version),
        "source_vintages": {
            a.code: (a.provider_vintage or a.information_day, b.provider_vintage or b.information_day)
            for a, b in zip(old.sources, new.sources, strict=True)
        },
        "contribution_changes_pp": {
            k: new_effects.get(k, 0) - old_effects.get(k, 0)
            for k in sorted(old_effects.keys() | new_effects.keys())
        },
        "interpretation": "Associations. A stage change also changes the fitted mapping.",
    }


class Engine:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.panel = Panel()
        self.code = identity(
            {
                p.name: digest(p.read_bytes())
                for p in sorted(Path(__file__).parent.glob("*.py"))
                if p.name in {"contracts.py", "panel.py", "bridge.py", "metrics.py", "engine.py"}
            }
        )
        self._evaluations = {}
        self.skipped = {}

    def load_run(self, run_id):
        return _load(self.root, "runs", run_id, Nowcast)

    def load_artifact(self, artifact_id):
        return _load(self.root, "artifacts", artifact_id, Artifact)

    def fit(self, design, method="ridge"):
        """Cache by training data, specification and stage. Never include the prediction vector."""
        check(method in MODELS)
        training_hash = identity([row.model_dump(mode="json") for row in design.training])
        settings = {
            "model_version": VERSION,
            "implementation_hash": self.code,
            "configuration_hash": self.panel.config_hash,
            "snapshot_id": design.snapshot_id,
            "archive_hash": design.archive_hash,
            "training_hash": training_hash,
            "training_inputs": design.train_inputs,
            "training_cutoff": design.training_cutoff,
            "stage": design.stage,
            "first_quarter": design.training[0].quarter,
            "last_quarter": design.training[-1].quarter,
            "observations": len(design.training),
        }
        key = identity(
            method,
            {**settings, "training_inputs": [e.model_dump(mode="json") for e in design.train_inputs]},
        )
        if (self.root / "artifacts" / (key + ".json")).exists():
            model = self.load_artifact(key)
            check(
                model.fit.method == method and all(getattr(model, k) == v for k, v in settings.items())
            )
            return key, model
        model = Artifact(**settings, fit=train(design, method, self.panel.cfg["ridge_penalty"]))
        return key, _store(self.root, "artifacts", key, model)

    def _issue(self, design, history):
        prior = prior_errors(history, design.stage, design.quarter, design.cutoff)
        artifact_id, model = self.fit(design)
        key = identity(
            artifact_id,
            design.quarter,
            design.cutoff,
            design.features.model_dump(mode="json"),
            [e.model_dump(mode="json") for e in design.inputs],
            [(r.run_id, r.actual.model_dump(mode="json")) for r in prior],
        )
        if (self.root / "runs" / (key + ".json")).exists():
            run = self.load_run(key)
            check(run.artifact_id == artifact_id and run.features == design.features)
            return run
        point, effects = predict(model.fit, design.features)
        intervals = bands(point, prior, self.panel.cfg["calibration_minimum"])
        result = Nowcast(
            run_id=key,
            recorded_at=now(),
            model_version=VERSION,
            quarter=design.quarter,
            cutoff=design.cutoff,
            stage=design.stage,
            snapshot_id=design.snapshot_id,
            artifact_id=artifact_id,
            training_cutoff=model.training_cutoff,
            training_start=model.first_quarter,
            training_end=model.last_quarter,
            training_n=model.observations,
            features=design.features,
            sources=design.inputs,
            point=point,
            intercept=model.fit.intercept,
            influences=effects,
            intervals=intervals,
            calibration_quarters=tuple(r.actual.quarter for r in prior),
            evaluated_metrics=score([r for r in prior if r.split == "holdout"], "ridge"),
            warnings=design.warnings + ("Few overlapping YoY outcomes. Intervals are exploratory.",),
        )
        return _store(self.root, "runs", key, result)

    def _walk(self, known_by, stage=None):
        """Only contact first-print records AFTER issuing that prediction, never beyond known_by."""
        rows = []
        panel = self.panel
        for dt in sorted(panel.eligibility):
            q = start_of_quarter(dt)
            m = dt.month - q.month + 1
            if (stage is not None and m != stage) or panel.confirmed[q] > known_by:
                continue
            if dt in self._evaluations:
                rows.append(self._evaluations[dt])
                continue
            try:
                design = panel.design("USA", q, dt)
            except Unavailable as exc:
                check(not panel.eligibility[dt], f"lost approved origin {dt}: {exc}")
                self.skipped[dt] = str(exc)
                continue
            check(panel.eligibility[dt], "origin outside readiness screen")
            run = self._issue(design, rows)
            if (self.root / "scores" / (run.run_id + ".json")).is_file():
                previous = _load(self.root, "scores", run.run_id, Evaluation)
                check(
                    previous.run_id == run.run_id
                    and previous.cutoff == dt
                    and previous.actual == panel.outcome(q, known_by=known_by)
                    and previous.estimates["ridge"] == run.point
                )
                self._evaluations[dt] = previous
                rows.append(previous)
                continue
            estimates = {"ridge": run.point}
            for name in MODELS:
                if name != "ridge":
                    _, model = self.fit(design, name)
                    estimates[name] = predict(model.fit, design.features)[0]
            actual = panel.outcome(q, known_by=known_by)
            result = Evaluation(
                actual=actual,
                cutoff=dt,
                stage=m,
                training_n=len(design.training),
                split="holdout" if q >= panel.holdout else "development",
                estimates=estimates,
                run_id=run.run_id,
                intervals=run.intervals,
            )
            self._evaluations[dt] = _store(self.root, "scores", run.run_id, result)
            rows.append(result)
        return rows

    def backtest(self):
        rows = self._walk(self.panel.research.review_day)
        for stage in (1, 2, 3):
            group = [r for r in rows if r.stage == stage]
            check(len(group) == self.panel.screen["USA", stage]["verified_origins"])
            check(sum(r.split == "holdout" for r in group) >= self.panel.rules["holdout"])
        payload = [r.model_dump(mode="json") for r in rows]
        key = identity(payload)
        with writer(self.root):
            path = self.root / "evaluations" / (key + ".json")
            if not path.exists():
                save(path, payload)
            check(identity(read(path)) == key, "changed evaluation artifact")
        return rows, key

    def infer(self, economy, quarter, cutoff, model_version=VERSION):
        design = self.panel.design(economy, quarter, cutoff, model_version)
        prior = self._walk(design.cutoff, design.stage)
        return self._issue(design, prior)

    def timeline(self, economy, quarter):
        q = date.fromisoformat(quarter) if isinstance(quarter, str) else quarter
        runs = (self.load_run(p.stem) for p in (self.root / "runs").glob("*.json"))
        return sorted(
            (r for r in runs if r.economy == economy and r.quarter == q),
            key=lambda r: (r.cutoff, r.recorded_at),
        )
