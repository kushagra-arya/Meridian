"""Direct, horizon-specific forecasts. Only a censored Window reaches these estimators."""

import warnings
from statistics import fmean

import lightgbm as lgb
import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import ElasticNet

from meridian.ingest.contracts import check

from .contracts import Model

ORDER = ("persistence", "mean", "seasonal_naive", "ets", "elastic_net", "lightgbm")


def methods(first_window, cfg):
    # This admission decision precedes selection and is fixed for the study.
    return ORDER if len(first_window.pairs) >= cfg["lightgbm_min_pairs"] else ORDER[:-1]


def exponential(values, alpha):
    state = values[0]
    sse = 0.0
    for value in values[1:]:
        error = value - state
        sse += error**2
        state += alpha * error
    return sse, state


def matrix(w):
    x = np.asarray([e.x for e in w.pairs], dtype="float64")
    change = np.asarray([e.actual - e.x[0] for e in w.pairs], dtype="float64")
    check(np.isfinite(x).all() and np.isfinite(change).all())
    return x, change


def fit(w, name, cfg, seed):
    if name == "persistence":
        return Model(method=name, params={}, terms=("last",))
    if name == "seasonal_naive":
        return Model(method=name, params={"target_lag": 12}, terms=("last", "seasonal_minus_last"))
    values = [v for _, v in w.series]
    if name == "mean":
        return Model(method=name, params={}, intercept=fmean(values))
    if name == "ets":
        # Additive error, no trend or seasonal component. No observation means no state update.
        _, alpha, state = min(
            (loss, a, state) for a in cfg["ets_alphas"] for loss, state in [exponential(values, a)]
        )
        return Model(method=name, params={"alpha": alpha, "form": "ETS(A,N,N)"}, intercept=state)
    x, y = matrix(w)
    if name == "elastic_net":
        # Population moments of this horizon's completed training pairs only.
        centers = x.mean(axis=0)
        scale = x.std(axis=0)
        scale[scale < 1e-12] = 1
        ym = float(y.mean())
        ys = float(y.std()) or 1.0
        params = {**cfg["elastic_net"], "selection": "cyclic", "random_state": seed}
        with warnings.catch_warnings():
            warnings.simplefilter("error", ConvergenceWarning)
            reg = ElasticNet(**params).fit((x - centers) / scale, (y - ym) / ys)
        return Model(
            method=name,
            params=params,
            terms=w.terms,
            centers=tuple(centers),
            scales=tuple(scale),
            coefficients=tuple(reg.coef_ * ys),
            intercept=ym + float(reg.intercept_) * ys,
        )
    check(name == "lightgbm" and len(w.pairs) >= cfg["lightgbm_min_pairs"], "insufficient tree sample")
    params = {
        **cfg["lightgbm"],
        "objective": "regression",
        "seed": seed,
        "deterministic": True,
        "force_col_wise": True,
        "num_threads": 1,
        "verbosity": -1,
        "device_type": "cpu",
    }
    rounds = params.pop("n_estimators")
    ds = lgb.Dataset(x, label=y, feature_name=list(w.terms))
    tree = lgb.train(params, ds, num_boost_round=rounds)
    return Model(
        method=name, terms=w.terms, params={**params, "rounds": rounds}, tree=tree.model_to_string()
    )


def predict(model, w):
    x = w.x
    if model.method == "persistence":
        return x[0]
    if model.method == "seasonal_naive":
        return x[0] + x[4]
    if model.method in ("mean", "ets"):
        return model.intercept
    check(model.terms == w.terms, "unexpected feature order")
    if model.method == "elastic_net":
        delta = model.intercept + sum(
            b * (v - m) / s
            for v, m, s, b in zip(x, model.centers, model.scales, model.coefficients, strict=True)
        )
    else:
        tree = lgb.Booster(model_str=model.tree)
        delta = float(tree.predict(np.asarray([x]), num_threads=1)[0])
    return x[0] + delta
