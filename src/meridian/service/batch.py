"""Operator-only batch gates. The HTTP service has no path to this module."""

from datetime import date

from meridian.backfill.archive import read, save
from meridian.ingest.contracts import check, identity
from meridian.models.forecast import Disabled
from meridian.models.forecast import Engine as Monthly
from meridian.models.forecast.contracts import TARGETS
from meridian.models.nowcast import Engine as Quarterly
from meridian.models.nowcast.panel import VERSION

from .registry import POINTER, ROOT, load_registry, publish


def due(previous_end, latest):
    # One newly observed monthly or quarterly target is the minimum release increment.
    return previous_end is None or latest > previous_end


def batch(action):
    check(action in ("plan", "train", "infer"))
    previous = load_registry(read(POINTER)["registry_id"]) if POINTER.exists() else None
    old = [m for m in previous.models.values() if m.active] if previous else []
    monthly = Monthly()
    quarterly = Quarterly()
    results = []
    changed = False
    for target in TARGETS:
        for h in monthly.cfg["horizons"]:
            try:
                data = monthly.data(target, h)
                w = data.live_window()
                prior = next(
                    (
                        m
                        for m in old
                        if m.task == "monthly"
                        and m.target == target
                        and m.horizon == h
                        and m.role == "selected"
                    ),
                    None,
                )
                needs_fit = monthly.changed(target, h, "train")
                decision = "unchanged"
                if needs_fit:
                    if due(prior.training_end if prior else None, w.series[-1][0]):
                        decision = "training_due"
                        if action == "train":
                            monthly.train(target, h)
                            decision = "trained"
                    else:
                        decision = "await_new_target_or_review"
                elif monthly.changed(target, h, "forecast"):
                    decision = "inference_due"
                    if action == "infer":
                        monthly.forecast(target, (h,))
                        decision = "issued"
                        changed = True
                results.append((target, h, decision))
            except Disabled:
                results.append((target, h, "insufficient_recent_history"))
    panel = quarterly.panel
    for t in panel.live["cuts"]:
        dt = date.fromisoformat(t)
        design = panel.design("USA", panel.current, dt, VERSION)
        stage = design.stage
        prior = next(
            (m for m in old if m.task == "nowcast" and m.role == "primary" and m.stage == stage), None
        )
        trained = (
            prior
            and prior.training_cutoff == design.training_cutoff
            and prior.snapshot_id == design.snapshot_id
        )
        receipt = (
            next(
                (
                    p
                    for p in previous.predictions
                    if p.kind == "retrospective_nowcast"
                    and p.cutoff == dt
                    and p.snapshot_id == design.snapshot_id
                    and p.result.features == design.features
                    and p.result.sources == design.inputs
                ),
                None,
            )
            if previous
            else None
        )
        decision = "unchanged"
        if not trained:
            key = identity(
                "training",
                design.snapshot_id,
                design.training_cutoff,
                stage,
                quarterly.code,
                panel.config_hash,
            )
            marker = ROOT / "training" / (key + ".json")
            if marker.exists():
                quarterly.load_artifact(read(marker)["artifact_id"])
                trained = True
            elif due(prior.training_end if prior else None, design.training[-1].quarter):
                decision = "training_due"
                if action == "train":
                    fit_id, _ = quarterly.fit(design)
                    save(marker, {"artifact_id": fit_id})
                    decision = "trained"
            else:
                decision = "await_new_target_or_review"
        if trained and not receipt:
            decision = "inference_due"
            if action == "infer":
                quarterly.infer("USA", panel.current, dt)
                changed = True
                decision = "issued"
        results.append(("usa_nowcast", stage, decision))
    if changed:
        publish()
    return {"action": action, "decisions": results, "published": changed}
