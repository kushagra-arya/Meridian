"""Deterministic one- and two-signal bridges. Closed forms avoid a numerical runtime for 2x2 fits."""

from math import copysign, fsum, sqrt
from statistics import fmean, pstdev

from meridian.ingest.contracts import check

from .contracts import MODELS, Fit, Influence, Unavailable


def vector(signal, names):
    values = tuple(getattr(signal, key) for key in names)
    if any(v is None for v in values):
        raise Unavailable("Bridge signal missing. No forward filling.")
    return values


def train(design, method, penalty):
    """All moments, outcome means and PCA directions come exclusively from training rows."""
    check(method in MODELS and penalty > 0)
    rows = design.training
    check(len(rows) >= 60)
    y = [r.target for r in rows]
    average = fmean(y)
    if method == "average":
        return Fit(
            method=method, names=(), centers=(), scales=(), weights=(), intercept=average, penalty=0
        )
    if method == "persistence":
        return Fit(
            method=method,
            names=("gdp_yoy",),
            centers=(0,),
            scales=(1,),
            weights=(1,),
            intercept=0,
            penalty=0,
        )
    names = ("gdp_yoy",)
    if method != "lag_ridge":
        monthly = (
            "qtd_mean_payroll_yoy" if method == "qtd_ridge" and design.stage > 1 else "payroll_yoy"
        )
        names += (monthly,)
    columns = tuple(zip(*(vector(row.features, names) for row in rows), strict=True))
    centers = tuple(map(fmean, columns))
    scales = tuple(map(pstdev, columns))
    check(min(scales) > 1e-12, "constant predictor")
    z = [[(v - m) / s for v in x] for x, m, s in zip(columns, centers, scales, strict=True)]
    cross = [fmean(xi * (yi - average) for xi, yi in zip(x, y, strict=True)) for x in z]
    diag = 1 + penalty
    loadings = ()
    fraction = None
    if len(z) == 1:
        weights = (cross[0] / diag,)
    else:
        rho = fmean(a * b for a, b in zip(*z, strict=True))
        if method == "pca_ridge":
            # Standardized covariance [[1,rho],[rho,1]] has largest eigenvalue 1+abs(rho).
            loadings = (1 / sqrt(2), copysign(1 / sqrt(2), rho))
            fraction = (1 + abs(rho)) / 2
            slope = fsum(x * y for x, y in zip(loadings, cross, strict=True)) / (diag + abs(rho))
            weights = tuple(slope * x for x in loadings)
        else:
            determinant = diag**2 - rho**2
            weights = (
                (diag * cross[0] - rho * cross[1]) / determinant,
                (diag * cross[1] - rho * cross[0]) / determinant,
            )
    return Fit(
        method=method,
        names=names,
        centers=centers,
        scales=scales,
        weights=weights,
        intercept=average,
        penalty=penalty,
        pc_loadings=loadings,
        explained_fraction=fraction,
    )


def predict(fit, signal):
    values = vector(signal, fit.names)
    effects = []
    for name, value, m, s, b in zip(
        fit.names, values, fit.centers, fit.scales, fit.weights, strict=True
    ):
        z = (value - m) / s
        effects.append(
            Influence(
                name=name, value=value, standardized_value=z, coefficient=b, contribution_pp=z * b
            )
        )
    return fit.intercept + fsum(e.contribution_pp for e in effects), tuple(effects)
