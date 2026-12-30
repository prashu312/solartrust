"""Statistics for paired forecasts and estimates: calendar blocks, seed-level losses, non-inferiority and multiple comparisons.

One rule everywhere: the number that is reported and the number whose interval is reported come from the same per-hour loss.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

SEED = 20240611


class InsufficientData(ValueError):
    """A cohort is empty or too small. Statistics on it would be meaningless."""

    def __init__(self, reason: str, action: str = "Choose a longer evaluation period."):
        super().__init__(f"{reason} {action}")
        self.reason, self.action = reason, action

    def as_dict(self) -> dict:
        return {"status": "insufficient_data", "reason": self.reason, "suggested_action": self.action}


def calendar(day, period: tuple[str, str] | None = None) -> pd.DatetimeIndex:
    """Every calendar date of the half-open period, or from the first to the last observed date."""
    d = pd.DatetimeIndex(pd.to_datetime(np.asarray(day)))
    if not len(d):
        raise InsufficientData("There are no observations in the selected period.")
    a, b = (pd.Timestamp(period[0]), pd.Timestamp(period[1]) - pd.Timedelta("1D")) if period else (d.min(), d.max())
    return pd.date_range(a, b, freq="D")


def _daily(values: np.ndarray, day, cal: pd.DatetimeIndex) -> tuple[np.ndarray, np.ndarray]:
    """Sum and count per calendar date. Dates without observations stay in place with zero weight. values: (..., hours)."""
    k = cal.get_indexer(pd.DatetimeIndex(pd.to_datetime(np.asarray(day))))
    if (k < 0).any():
        raise ValueError("Observations lie outside the stated period.")
    v = np.atleast_2d(values)
    return np.stack([np.bincount(k, x, len(cal)) for x in v]), np.bincount(k, minlength=len(cal))


def _blocks(rng, k: int, block: int, n: int) -> np.ndarray:
    m = int(np.ceil(k / block))
    start = rng.integers(0, max(k - block + 1, 1), (n, m))
    return (start[:, :, None] + np.arange(min(block, k))).reshape(n, -1)[:, :k]


def block_bootstrap(loss_a, loss_b, day, block: int = 7, n: int = 2000, seed: int = SEED, period: tuple[str, str] | None = None, seeds: bool = False) -> dict:
    """Mean loss difference a - b with a paired moving-block bootstrap over true calendar days.

    Losses may be (hours,) or (random seeds, hours); the estimand is the mean over seeds and hours. With `seeds=True` the seeds are resampled too,
    so the interval covers variation over time and over random initialisation. Resampled periods without any observation are drawn again.
    """
    a, b = np.atleast_2d(np.asarray(loss_a, float)), np.atleast_2d(np.asarray(loss_b, float))
    if a.shape[1] != b.shape[1] or a.shape[1] != len(day):
        raise ValueError("Losses must be paired hour by hour.")
    cal = calendar(day, period)
    (sa, cnt), (sb, _) = _daily(a, day, cal), _daily(b, day, cal)
    k, rng = len(cal), np.random.default_rng(seed)
    ma, mb = sa.mean(0), sb.mean(0)
    idx = _blocks(rng, k, block, n)
    den = cnt[idx].sum(1)
    for _ in range(20):
        empty = den == 0
        if not empty.any():
            break
        idx[empty] = _blocks(rng, k, block, int(empty.sum()))
        den = cnt[idx].sum(1)
    if (den == 0).any():
        raise InsufficientData("Too few days have observations for a block bootstrap.")
    if seeds:
        pa, pb = (rng.integers(0, s.shape[0], (n, s.shape[0])) for s in (sa, sb))
        num = np.array([(sa[i].mean(0) - sb[j].mean(0))[t].sum() for i, j, t in zip(pa, pb, idx)])
    else:
        num = (ma - mb)[idx].sum(1)
    boot = num / den
    d = float((ma - mb).sum() / cnt.sum())
    centred = boot - boot.mean()
    sd = float(boot.std(ddof=1)) if n > 1 else None
    return {"difference": d, "ci": [float(np.quantile(boot, .025)), float(np.quantile(boot, .975))], "upper_one_sided_95": float(np.quantile(boot, .95)), "p_value": float((np.sum(np.abs(centred) >= abs(d)) + 1) / (n + 1)), "standard_error": sd,
            "hours": int(cnt.sum()), "days": k, "observed_days": int((cnt > 0).sum()), "block_days": block, "blocks": int(np.ceil(k / block)), "resamples": n, "covers": "time and random seeds" if seeds else "time", "seeds": [int(a.shape[0]), int(b.shape[0])]}


def effect_size(loss_a, loss_b, day) -> float | None:
    """Mean daily loss difference divided by its standard deviation over days (descriptive)."""
    a, b = (np.atleast_2d(np.asarray(x, float)).mean(0) for x in (loss_a, loss_b))
    g = pd.Series(a - b).groupby(np.asarray(day)).mean()
    return float(g.mean() / g.std(ddof=1)) if len(g) > 2 and g.std(ddof=1) > 0 else None


def hac_test(loss_a, loss_b, day, lags: int | None = None) -> dict:
    """Diebold-Mariano style test on daily mean losses with a Newey-West variance and the small-sample correction."""
    a, b = (np.atleast_2d(np.asarray(x, float)).mean(0) for x in (loss_a, loss_b))
    d = pd.Series(a - b).groupby(np.asarray(day)).mean().to_numpy()
    n = len(d)
    if n < 20:
        raise InsufficientData("Fewer than 20 days are available for this test.")
    h = lags if lags is not None else int(np.floor(4 * (n / 100) ** (2 / 9))) + 1
    e = d - d.mean()
    v = float(e @ e / n + 2 * sum((1 - k / (h + 1)) * float(e[k:] @ e[:-k]) / n for k in range(1, h + 1)))
    t = float(d.mean() / np.sqrt(max(v, 1e-18) / n)) * np.sqrt(max((n + 1 - 2 * h + h * (h - 1) / n) / n, 1e-9))
    return {"statistic": float(t), "p_value": float(2 * stats.t.sf(abs(t), n - 1)), "days": n, "lags": h}


def holm(p: dict[str, float]) -> dict[str, float]:
    """Holm-adjusted p-values for one family of comparisons."""
    out, last, m = {}, 0.0, len(p)
    for i, (k, v) in enumerate(sorted(p.items(), key=lambda x: x[1])):
        last = max(last, min(1.0, (m - i) * v))
        out[k] = last
    return out


def non_inferiority(boot: dict, margin: float) -> dict:
    """H0: extra error >= margin. Decided with the two-sided 95% interval (stricter than a one-sided 5% test); the one-sided bound is shown beside it."""
    return {"margin_kw": margin, "non_inferior": boot["ci"][1] < margin, "non_inferior_one_sided_95": boot["upper_one_sided_95"] < margin, "convention": "upper limit of the two-sided 95% interval below the margin", "room_kw": margin - boot["ci"][1]}


def block_sensitivity(loss_a, loss_b, day, period=None, blocks=(3, 7, 14, 28), n: int = 2000) -> dict:
    return {str(b): block_bootstrap(loss_a, loss_b, day, b, n, period=period)["ci"] for b in blocks}
