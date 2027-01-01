"""US real GDP bridge. No networking or training at import."""

from .contracts import Nowcast, Unavailable
from .engine import Engine, change_between
from .panel import VERSION


def nowcast(economy, target_quarter, cutoff, model_version=VERSION) -> Nowcast:
    """Use Engine.infer directly for repeated calls sharing one pinned snapshot."""
    return Engine().infer(economy, target_quarter, cutoff, model_version)


__all__ = ["VERSION", "Engine", "Nowcast", "Unavailable", "change_between", "nowcast"]
