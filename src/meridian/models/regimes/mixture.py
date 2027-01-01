"""Training-prefix preprocessing, mixture screening and expanding re-fit sensitivity."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
from sklearn.metrics import adjusted_rand_score
from sklearn.mixture import GaussianMixture
from sklearn.preprocessing import StandardScaler

from meridian.models.evidence import Record


class Diagnostic(Record):
    k: int
    bic: float
    converged: bool
    min_share: float
    seed_ari: float | None
    supported: bool
    log_likelihood: float


@dataclass
class Mixture:
    lower: np.ndarray
    upper: np.ndarray
    scaler: StandardScaler
    model: GaussianMixture

    def probabilities(self, x):
        return self.model.predict_proba(self.scaler.transform(np.clip(x, self.lower, self.upper)))

    @property
    def centers(self):
        return self.scaler.inverse_transform(self.model.means_)


def fit(x, k, cfg, seed):
    tail = cfg["tail"]
    lo, hi = np.quantile(x, [tail, 1 - tail], axis=0)
    scaler = StandardScaler()
    z = scaler.fit_transform(np.clip(x, lo, hi))
    model = GaussianMixture(
        n_components=k,
        covariance_type="diag",
        n_init=4,
        reg_covar=0.01,
        random_state=seed,
        max_iter=300,
    ).fit(z)
    return Mixture(lo, hi, scaler, model), model.bic(z), model.score(z)


def screen(x, cfg):
    choices = {}
    diagnostics = []
    for k in cfg["components"]:
        models = [fit(x, k, cfg, s) for s in cfg["seeds"]]
        labels = [m.probabilities(x).argmax(axis=1) for m, _, _ in models]
        ari = min(adjusted_rand_score(a, b) for a, b in combinations(labels, 2)) if k > 1 else None
        ix = min(range(len(models)), key=lambda i: models[i][1])
        best, bic, score = models[ix]
        share = np.bincount(labels[ix], minlength=k).min() / len(x)
        converged = all(m.model.converged_ for m, _, _ in models)
        ok = converged and share >= cfg["min_share"] and (k == 1 or ari >= cfg["min_ari"])
        diagnostics.append(
            Diagnostic(
                k=k,
                bic=bic,
                converged=converged,
                min_share=share,
                seed_ari=ari,
                supported=bool(ok),
                log_likelihood=score,
            )
        )
        if ok:
            choices[k] = best
    baseline = next(d for d in diagnostics if d.k == 1)
    eligible = [d for d in diagnostics if d.supported and d.bic <= baseline.bic - cfg["bic_gain"]]
    winner = min(eligible, key=lambda d: d.bic) if eligible else baseline
    return choices.get(winner.k) if winner.k > 1 else None, diagnostics


def rejected_diagnostics(x, n, cfg, diagnostics):
    """Stress-test the best converged multi-component alternative without issuing its states."""
    candidates = [d for d in diagnostics if d.k > 1 and d.converged]
    if not candidates:
        return {}
    k = min(candidates, key=lambda d: d.bic).k
    best = min((fit(x[:n], k, cfg, s) for s in cfg["seeds"]), key=lambda item: item[1])[0]
    frozen = best.probabilities(x).argmax(axis=1)
    aris = []
    for j in range(n, len(x)):
        update, _, _ = fit(x[:j], k, cfg, cfg["seeds"][0])
        if update.model.converged_:
            aris.append(adjusted_rand_score(frozen[:j], update.probabilities(x[:j]).argmax(axis=1)))
    return {
        "rejected_k": k,
        "rejected_centroids_pp": best.centers.tolist(),
        "rejected_training_counts": np.bincount(frozen[:n], minlength=k).tolist(),
        "rejected_forward_counts": np.bincount(frozen[n:], minlength=k).tolist(),
        "refits": len(aris),
        "median_ari": float(np.median(aris)) if aris else None,
        "min_ari": float(min(aris)) if aris else None,
    }
