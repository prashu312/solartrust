"""Persistence rules that group unusual intervals into review events."""
from __future__ import annotations

import pandas as pd

MIN_RUN = 3
FIXED_PCT = 20.0


def group_events(f: pd.DataFrame, low: pd.Series, min_run: int = MIN_RUN) -> list[tuple[int, int, int]]:
    """Find runs of >= min_run consecutive alertable intervals with low == 1 inside one daylight period.

    Returns (first, last, confirm) positions. Rules:
    * three in a row must happen on the same day (dusk plus next dawn does not count);
    * confirmed runs on successive days join into one event if nothing normal was seen between them;
    * low == -1 (inconclusive, see rule_masks) neither extends nor breaks a run;
    * missing, partial or implausible daylight readings break a run.
    """
    alertable, comparable, lit, lowv = (f.alertable.to_numpy(), f.comparable.to_numpy(), f.lit.to_numpy(), low.to_numpy())
    out: list[tuple[int, int, int]] = []
    days: list[list[int]] = [[]]           # low intervals, one list per daylight period

    def close():
        good = [k for k, d in enumerate(days) if len(d) >= min_run]
        if good:
            out.append((days[good[0]][0], days[good[-1]][-1], days[good[0]][min_run - 1]))
        days[:] = [[]]
    for i in range(len(f)):
        if alertable[i]:
            if lowv[i] == 1:
                days[-1].append(i)
            elif lowv[i] == 0:
                close()
        elif not lit[i]:
            if days[-1]:
                days.append([])
        elif not comparable[i]:
            close()
    close()
    return out


def rule_masks(f: pd.DataFrame, fixed_pct: float = FIXED_PCT) -> dict[str, pd.Series]:
    """1 = low, 0 = normal, -1 = inconclusive (zero output while the lower bound is itself zero)."""
    r = {"fixed_pct": (f.measured_kw < f.physics_kw * (1 - fixed_pct / 100)).astype(int)}
    for rule, col in (("physics_band", "physics_lo"), ("ml_band", "ml_lo")):
        if col in f and f[col].notna().any():
            low = (f.measured_kw < f[col] - 1e-9).astype(int)
            r[rule] = low.mask((f[col] <= 1e-9) & (f.measured_kw <= 1e-9), -1)
    return r


def describe(f: pd.DataFrame, span: tuple[int, int, int], minutes: int, limit: float, rule: str, tz: str) -> dict:
    a, b, c = span
    w = f.iloc[a:b + 1]
    v = w[w.alertable & w.comparable]
    h = minutes / 60
    ref = "ml_kw" if rule == "ml_band" else "physics_kw"
    lo, hi = {"ml_band": ("ml_lo", "ml_hi"), "physics_band": ("physics_lo", "physics_hi")}.get(rule, (None, None))
    gap = float((v[ref] - v.measured_kw).sum() * h)
    zero = float((v.measured_kw <= 0.01 * v[ref]).mean())
    flat = v.measured_kw.diff().abs().lt(1e-6)
    frozen = zero < 0.5 and len(v) > 4 and float(flat.mean()) > 0.8
    clip = float((v.measured_kw >= 0.97 * limit).mean())
    if frozen:
        flag, check = "possible_stuck_reading", "Compare the meter register with the logger: the value did not change for most of this period."
    elif zero > 0.8:
        flag, check = "zero_output", "Review inverter logs and AC breaker or grid-outage records for this period, and confirm that the meter was communicating."
    elif clip > 0.5:
        flag, check = "possible_clipping", "Check inverter power-limit settings before treating this as a loss."
    else:
        flag, check = "low_output", "Review inverter logs for units offline or derated, then check for soiling, shading or a curtailment instruction."
    out = {
        "start": w.index[0], "end": w.index[-1] + pd.Timedelta(f"{minutes}min"), "confirmed_at": f.index[c] + pd.Timedelta(f"{minutes}min"),
        "rule": rule, "flag": flag, "intervals": len(v), "daylight_hours": float(len(v) * h),
        "days": len(set(v.index.tz_convert(tz).date)), "expected_kwh": float(v[ref].sum() * h), "measured_kwh": float(v.measured_kw.sum() * h),
        "gap_kwh": gap, "physics_gap_kwh": float((v.physics_kw - v.measured_kw).sum() * h),
        "mean_ghi": float(v.ghi.mean()), "zero_share_pct": zero * 100, "next_check": check,
    }
    # Interval bounds summed: deliberately conservative because errors within one event are correlated.
    out["gap_low_kwh"] = float((v[lo] - v.measured_kw).sum() * h) if lo else None
    out["gap_high_kwh"] = float((v[hi] - v.measured_kw).sum() * h) if hi else None
    return out


def sensor_gaps(f: pd.DataFrame, minutes: int) -> list[dict]:
    """Daylight stretches that cannot be judged. Missing telemetry is not the same as a measured zero."""
    bad = (f.lit & (f.meter_status != "ok")).to_numpy()
    out, i = [], 0
    while i < len(f):
        if bad[i]:
            j = i
            while j + 1 < len(f) and bad[j + 1]:
                j += 1
            out.append({"start": f.index[i], "end": f.index[j] + pd.Timedelta(f"{minutes}min"), "intervals": j - i + 1,
                        "reason": ", ".join(sorted(set(f.meter_status.iloc[i:j + 1])))})
            i = j
        i += 1
    return out


def clipping_share(f: pd.DataFrame, limit: float) -> float:
    v = f[f.alertable & f.comparable]
    return float((v.measured_kw >= 0.98 * limit).mean() * 100) if len(v) else 0.0
