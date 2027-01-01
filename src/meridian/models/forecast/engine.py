"""Local, auditable training and issuance with per-target content keys and read-only reuse."""

import platform
from importlib.metadata import version
from pathlib import Path

from pydantic import TypeAdapter

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import Digest, check, digest, identity, now

from .contracts import Artifact, Disabled, Prediction, Sequence, Study
from .estimators import fit, predict
from .evaluation import evaluate
from .panel import Catalogue

ROOT = Path("data/models/forecast")
CATEGORIES = {
    "studies": (Study, "study_id"),
    "fits": (Artifact, "artifact_id"),
    "issues": (Prediction, "forecast_id"),
}


def load(root, category, key):
    TypeAdapter(Digest).validate_python(key)
    model, id_field = CATEGORIES[category]
    obj = read(root / category / (key + ".json"))
    check(
        identity(obj["payload"]) == obj["checksum"] and obj["payload"][id_field] == key,
        "forecast artifact checksum or identity mismatch",
    )
    return model.model_validate(obj["payload"])


def persist(root, category, item):
    model, id_field = CATEGORIES[category]
    check(isinstance(item, model))
    key = getattr(item, id_field)
    path = root / category / (key + ".json")
    payload = item.model_dump(mode="json")
    with writer(root):
        if path.exists():
            other = load(root, category, key)
            excluded = {"timestamp", "created_at"}
            check(
                other.model_dump(exclude=excluded) == item.model_dump(exclude=excluded),
                "immutable record differs",
            )
            return other
        save(path, {"checksum": identity(payload), "payload": payload})
        return load(root, category, key)


class Engine:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.catalogue = Catalogue()
        self.cfg = self.catalogue.cfg
        self.libraries = {
            p: version(p)
            for p in ("numpy", "scipy", "scikit-learn", "lightgbm", "joblib", "threadpoolctl")
        }
        self.libraries["python"] = platform.python_version()
        self.code = identity(
            {
                p.name: digest(p.read_bytes())
                for p in sorted(Path(__file__).parent.glob("*.py"))
                if p.stem in ("panel", "estimators", "evaluation", "contracts", "engine")
            }
        )
        self._data = {}
        self._studies = {}

    def data(self, name, horizon):
        self.catalogue.require(name, horizon)
        if (name, horizon) not in self._data:
            self._data[name, horizon] = self.catalogue.load(name, horizon)
        return self._data[name, horizon]

    def _keys(self, name, h):
        d = self.data(name, h)
        r = d.registry
        spec = identity(
            self.cfg["version"],
            self.cfg["targets"][name],
            self.cfg["splits"][r.country],
            self.cfg["seed"],
            self.cfg["selection"],
            self.cfg["embargo_months"],
            self.catalogue.policy["methods"][r.method],
        )
        # Ignore unrelated provider updates. The stored study pins its original source snapshot.
        return spec, identity(r.fingerprint, h, spec, self.libraries, self.code)

    def changed(self, name, h, action):
        _, key = self._keys(name, h)
        if not (self.root / "studies" / (key + ".json")).exists():
            return True
        load(self.root, "studies", key)
        if action == "backtest":
            return False
        d = self.data(name, h)
        w = d.live_window()
        key = identity("fit", key, w.series[-1][0])
        for category in ("fits", "issues"):
            if category == "issues":
                key = identity("issue", key, d.registry.review_day, w.x)
            if not (self.root / category / (key + ".json")).exists():
                return True
            load(self.root, category, key)
            if action == "train":
                return False
        return False

    def backtest(self, name, horizon):
        spec, key = self._keys(name, horizon)
        if key in self._studies:
            return self._studies[key]
        data = self.data(name, horizon)
        if (self.root / "studies" / (key + ".json")).exists():
            study = load(self.root, "studies", key)
            check(study.registry.fingerprint == data.registry.fingerprint and study.horizon == horizon)
        else:
            result = evaluate(data, self.cfg)
            study = Study(
                study_id=key,
                version=self.cfg["version"],
                spec_hash=spec,
                implementation_hash=self.code,
                seed=self.cfg["seed"],
                libraries=self.libraries,
                registry=data.registry,
                horizon=horizon,
                parameters=self.cfg["selection"],
                created_at=now(),
                **result,
            )
            study = persist(self.root, "studies", study)
        self._studies[key] = study
        return study

    def train(self, name, horizon):
        data = self.data(name, horizon)
        w = data.live_window()
        study = self.backtest(name, horizon)
        key = identity("fit", study.study_id, w.series[-1][0])
        if (self.root / "fits" / (key + ".json")).exists():
            return load(self.root, "fits", key)
        model = fit(w, study.champion, self.cfg["selection"], study.seed)
        state = Artifact(
            artifact_id=key,
            study_id=study.study_id,
            snapshot_id=data.registry.snapshot_id,
            version=study.version,
            horizon=horizon,
            name=name,
            training_start=w.series[0][0],
            training_end=w.series[-1][0],
            train_count=len(w.series),
            training_pairs=len(w.pairs),
            fitted=model,
            created_at=now(),
        )
        return persist(self.root, "fits", state)

    def _issue(self, name, h):
        data = self.data(name, h)
        w = data.live_window()
        r = data.registry
        state = self.train(name, h)
        study = self.backtest(name, h)
        check(state.study_id == study.study_id and state.fitted.method == study.champion)
        key = identity("issue", state.artifact_id, r.review_day, w.x)
        if (self.root / "issues" / (key + ".json")).exists():
            return load(self.root, "issues", key)
        point = predict(state.fitted, w)
        a, b = study.calibration
        warnings = list(r.warnings)
        warnings.append("Snapshot date can precede month-end. Evaluation uses month-end origins.")
        if (study.results[study.champion].skill or 0) < 0:
            warnings.append(
                "Experimental. The validation choice lost to persistence on the final test."
            )
        if b.radius is None:
            warnings.append("95% interval withheld. " + b.warning)
        warnings.append(
            "Exploratory fixed historical error bands. Regime shifts and overlap can invalidate calibration."
        )
        future = Prediction(
            forecast_id=key,
            study_id=study.study_id,
            artifact_id=state.artifact_id,
            snapshot_id=r.snapshot_id,
            model_version=study.version,
            champion=study.champion,
            series_id=r.series_id,
            name=name,
            country=r.country,
            source=r.source,
            unit=r.unit,
            transform=r.transform,
            cutoff=r.review_day,
            target=w.target,
            horizon=h,
            training_start=state.training_start,
            training_end=state.training_end,
            observed_n=state.train_count,
            point=point,
            persistence=w.x[0],
            range80=a.bounds(point, rate=not data.index),
            range95=b.bounds(point, rate=not data.index),
            calibration_n=a.n,
            freshness=r.freshness,
            timestamp=now(),
            warnings=tuple(warnings),
        )
        return persist(self.root, "issues", future)

    def forecast(self, name, horizons=(1, 3, 6)):
        requested = tuple(horizons)
        check(requested and len(set(requested)) == len(requested), "expected distinct horizons")
        for h in requested:
            self.catalogue.require(name, h)
        issues = []
        withheld = {}
        for h in sorted(requested):
            try:
                issues.append(self._issue(name, h))
            except Disabled as exc:
                withheld[str(h)] = str(exc)
        return Sequence(
            name=name, cutoff=self.catalogue.db.review_day, forecasts=tuple(issues), withheld=withheld
        )
