"""Retrospective validation and reproducible, immutable conditional path receipts."""

from datetime import date
from importlib.metadata import version
from math import sqrt
from pathlib import Path
from statistics import fmean

import numpy as np

from meridian.backfill.archive import read, save, writer
from meridian.ingest.contracts import check, digest, identity, now, shift_month

from .contracts import Estimate, Range, Record, Result, Score, Spec, Step, Unavailable
from .data import EXAMPLES, Archive, close
from .model import bootstrap, fit, limits, paths, ranges, simulate, trajectories

ROOT = Path("data/models/scenarios")


class Trial(Record):
    cutoff: date
    estimate: Estimate
    horizon: int
    quarter: date
    actual: float
    persistence: float
    baseline: Range


def validate(a):
    """Score after the entire path is constructed. Origin is the end of the bridge quarter."""
    trials = []
    # Last outcome for a four-step run needs four quarters after the bridge.
    for i in range(a.minimum + 1, len(a.dates) - 1):
        origin = a.dates[i]
        window = a.panel(origin)
        est = fit(window, a.cfg)
        h = min(a.cfg["max_horizon"], len(a.dates) - 1 - i)
        base = np.tile(window.anchor, (h, 1))
        coefs, noise = bootstrap(window, est, a.cfg["bootstrap"], h)
        baseline = ranges(
            simulate(window, est.coefficients, base)[0],
            simulate(window, coefs, base, innovations=noise),
        )
        for j in range(1, h + 1):
            q = shift_month(origin, 3 * j)
            trials.append(
                Trial(
                    cutoff=window.cutoff,
                    estimate=est,
                    horizon=j,
                    quarter=q,
                    actual=a.monthly["gdp"][q],
                    persistence=window.levels[-1, 0],
                    baseline=baseline[j],
                )
            )
    scores = []
    for h in range(1, a.cfg["max_horizon"] + 1):
        rows = [r for r in trials if r.horizon == h]
        if len(rows) < a.holdout:
            raise Unavailable("Horizon lacks the required diagnostic holdout")
        error = [r.baseline.point - r.actual for r in rows]
        naive = [r.persistence - r.actual for r in rows]
        mae = fmean(map(abs, error))
        ref = fmean(map(abs, naive))
        scores.append(
            Score(
                horizon=h,
                n=len(rows),
                mae=mae,
                rmse=sqrt(fmean(e**2 for e in error)),
                bias=fmean(error),
                persistence_mae=ref,
                persistence_rmse=sqrt(fmean(e**2 for e in naive)),
                skill=1 - mae / ref if ref else None,
                coverage80=fmean(r.baseline.lower80 <= r.actual <= r.baseline.upper80 for r in rows),
                width80=fmean(r.baseline.upper80 - r.baseline.lower80 for r in rows),
                coverage95=fmean(r.baseline.lower95 <= r.actual <= r.baseline.upper95 for r in rows),
                width95=fmean(r.baseline.upper95 - r.baseline.lower95 for r in rows),
            )
        )
    return tuple(trials), tuple(scores)


def sensitivity(panel, cfg):
    result = {}
    for lag in (1, 2):
        m = fit(panel, cfg, lag=lag)
        changes = {}
        for key in ("payroll", "funds"):
            for magnitude in (-0.5, 0.25, 0.5):
                spec = Spec(
                    name="sensitivity",
                    economy="USA",
                    variable=key,
                    kind="sustained",
                    unit="pp",
                    implementation=close(panel.current),
                    horizon=4,
                    values=(magnitude,),
                )
                base, alt, _ = paths(panel, spec, cfg)
                delta = simulate(panel, m.coefficients, alt, lag) - simulate(
                    panel, m.coefficients, base, lag
                )
                changes[f"{key} {magnitude:+.2f}"] = delta[0, 1:].tolist()
        result[str(lag)] = {"fit": m.model_dump(mode="json"), "delta_pp": changes}
    return result


def persist(root, folder, key, record):
    path = root / folder / (key + ".json")
    with writer(root):
        if not path.exists():
            save(path, {"id": key, "checksum": identity(record), "payload": record})
        stored = read(path)
        payload = stored["payload"]
        check(
            stored["id"] == key and identity(payload) == stored["checksum"], "invalid scenario receipt"
        )
        check(
            {k: v for k, v in payload.items() if k != "recorded_at"}
            == {k: v for k, v in record.items() if k != "recorded_at"},
            "immutable run mismatch",
        )
        return payload


class Engine:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.archive = Archive()
        self.reason = None
        a = self.archive
        try:
            a.prepare()
            self.panel = a.panel(a.current)
            self.estimate = fit(self.panel, a.cfg)
            self.bounds = limits(self.panel, a.cfg)
            self.trials, self.scores = validate(a)
        except Unavailable as exc:
            self.reason = str(exc)
            return
        self.model_id = identity(
            a.cfg,
            a.snapshot,
            a.lineage,
            self.estimate.model_dump(mode="json"),
            {
                p.name: digest(p.read_bytes())
                for p in sorted(Path(__file__).parent.glob("*.py"))
                if p.name in ("contracts.py", "data.py", "model.py", "engine.py")
            },
            version("numpy"),
            version("statsmodels"),
        )

    def require(self, economy):
        if economy == "IND":
            raise Unavailable(self.archive.india)
        if economy != "USA" or self.reason:
            raise Unavailable(self.reason or "No approved scenario design for this economy")

    def status(self):
        if self.reason:
            return {
                "USA": {"status": "unavailable", "reason": self.reason},
                "IND": {"status": "unavailable", "reason": self.archive.india},
            }
        return {
            "USA": {
                "status": "experimental_conditional",
                "model_id": self.model_id,
                "training_n": self.estimate.n,
                "bounds": {k: v.model_dump() for k, v in self.bounds.items()},
            },
            "IND": {"status": "unavailable", "reason": self.archive.india},
        }

    def run(self, spec):
        if not isinstance(spec, Spec):
            spec = Spec.model_validate(spec)
        self.require(spec.economy)
        a = self.archive
        w = self.panel
        base, alt, notes = paths(w, spec, a.cfg)
        settings = a.cfg["bootstrap"]
        baseline, scenario, delta, unstable = trajectories(w, self.estimate, base, alt, settings)
        steps = []
        for j in range(1, spec.horizon + 1):
            q = shift_month(w.current, 3 * j)
            steps.append(
                Step(
                    horizon=j,
                    quarter=q,
                    exposure_month=shift_month(q, -1),
                    baseline_funds_pct=base[j - 1, 1],
                    scenario_funds_pct=alt[j - 1, 1],
                    baseline_payroll_yoy=base[j - 1, 0],
                    scenario_payroll_yoy=alt[j - 1, 0],
                    baseline=baseline[j],
                    scenario=scenario[j],
                    delta_pp=delta[j],
                )
            )
        spec_data = spec.model_dump(mode="json")
        spec_id = identity(spec_data)
        run_id = identity(self.model_id, spec_id, w.cutoff)
        warnings = [
            "Experimental association only. No causal identification, policy advice or investment signal.",
            "Responses are unstable across fits and exposure lags. Do not rely on the sign.",
            "Overlapping YoY targets and changing conditions limit the short latest-revised evaluation.",
            "Bootstrap ranges exclude uncertainty in the supplied paths, model choice and structural change.",
        ]
        if any(s.skill is None or s.skill <= 0 for s in self.scores[: spec.horizon]):
            warnings.append(
                "Persistence matched or beat this baseline on at least one requested horizon."
            )
        if unstable:
            warnings.append(
                f"{unstable:.2%} of block refits have absolute GDP lag at least one. Retained for finite paths."
            )
        result = Result(
            run_id=run_id,
            spec_id=spec_id,
            model_id=self.model_id,
            validation_start=self.trials[0].cutoff,
            validation_end=self.trials[-1].cutoff,
            model_version=a.cfg["version"],
            snapshot_id=a.snapshot,
            cutoff=w.cutoff,
            recorded_at=now(),
            sources=a.sources,
            estimate=self.estimate,
            limits=self.bounds,
            bootstrap={**settings, "unstable_fraction": unstable},
            anchor_month=w.anchor_month,
            bridge_quarter=w.current,
            bridge=baseline[0],
            evaluation=self.scores[: spec.horizon],
            steps=steps,
            assumptions=(
                "Carry both latest observed monthly readings flat unless explicitly changed.",
                "Only one exposure may change. Quarter-close dates identify final monthly observations.",
                "Common bridge uses prior observed exposures. GDP then evolves recursively with no feedback to exposures.",
                "Paired moving-block coefficient and residual draws, common innovations for both paths.",
            ),
            warnings=warnings + notes,
        )
        persist(self.root, "inputs", spec_id, spec_data)
        return Result.model_validate(
            persist(self.root, "outputs", run_id, result.model_dump(mode="json"))
        )

    def examples(self):
        return [Spec.model_validate(row) for row in read(EXAMPLES)]
