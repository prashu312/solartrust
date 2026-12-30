"""Meter CSV validation, unit conversion and energy-conserving alignment."""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

SUPPORTED_MINUTES = (5, 10, 15, 30, 60)
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 250_000
VALUE_COLUMNS = {"ac_power_kw": "power", "ac_energy_kwh": "energy", "cumulative_kwh": "register"}


class ImportProblem(ValueError):
    """The whole file is unusable. `code` is stable for API clients."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class ParsedMeter:
    readings: pd.DataFrame                 # index ts (UTC interval start); kw, minutes, status, source_row
    rejected: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    unit: str = "power"
    total_rows: int = 0


def parse_meter_csv(raw: bytes, *, tz: str, ac_limit_kw: float, mapping: dict[str, str] | None = None,
                    time_convention: str = "start", naive_local: bool = False, default_minutes: int | None = None,
                    convert_register: bool = False) -> ParsedMeter:
    if len(raw) > MAX_BYTES:
        raise ImportProblem("file_too_large", f"The file is larger than {MAX_BYTES // 1024 // 1024} MB.")
    if time_convention not in ("start", "end"):
        raise ImportProblem("bad_time_convention", "time_convention must be 'start' or 'end'.")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str, keep_default_na=False, nrows=MAX_ROWS + 1, encoding="utf-8-sig")
    except Exception as e:
        raise ImportProblem("unreadable_csv", f"The file could not be read as UTF-8 CSV: {type(e).__name__}.") from e
    if len(df) > MAX_ROWS:
        raise ImportProblem("too_many_rows", f"The file has more than {MAX_ROWS} rows.")
    if df.empty:
        raise ImportProblem("empty_file", "The file has no data rows.")
    df.columns = [c.strip() for c in df.columns]
    if mapping:
        absent = [v for v in mapping.values() if v and v not in df.columns]
        if absent:
            raise ImportProblem("mapping_error", f"Mapped column not found: {', '.join(absent)}.")
        df = df.rename(columns={v: k for k, v in mapping.items() if v})
    if "timestamp" not in df:
        raise ImportProblem("missing_timestamp", "A 'timestamp' column is required. Map one of your columns to it.")
    present = [c for c in VALUE_COLUMNS if c in df]
    if len(present) != 1:
        raise ImportProblem("mixed_units" if present else "missing_value",
                            "Provide exactly one of ac_power_kw (interval mean) or ac_energy_kwh (interval total)."
                            + (f" Found: {', '.join(present)}." if present else ""))
    col = present[0]
    kind = VALUE_COLUMNS[col]
    if kind == "register" and not convert_register:
        raise ImportProblem("cumulative_register", "cumulative_kwh is a running register. Tick 'Convert cumulative register' to difference it.")
    if "interval_minutes" in df:
        mins = pd.to_numeric(df["interval_minutes"], errors="coerce")
    elif default_minutes:
        mins = pd.Series(float(default_minutes), index=df.index)
    else:
        raise ImportProblem("missing_interval", "An 'interval_minutes' column is required.")
    kinds = sorted(mins.dropna().unique())
    if len(kinds) != 1 or kinds[0] not in SUPPORTED_MINUTES:
        raise ImportProblem("unsupported_interval", f"interval_minutes must be one value from {SUPPORTED_MINUTES}. Found {kinds[:5]}.")
    minutes = int(kinds[0])

    reason = pd.Series("", index=df.index)
    text = df["timestamp"].str.strip()
    has_offset = text.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", regex=True)
    utc = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, UTC]")
    if has_offset.any():
        utc[has_offset] = pd.to_datetime(text[has_offset], utc=True, errors="coerce", format="ISO8601")
    naive = ~has_offset
    if naive.any():
        if naive_local:
            local = pd.to_datetime(text[naive], errors="coerce", format="ISO8601")
            amb = local.dt.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
            non = local.dt.tz_localize(tz, ambiguous=np.ones(len(local), bool), nonexistent="NaT")
            reason[naive] = np.select([local.isna(), amb.isna(), non.isna()],
                                      ["unreadable timestamp", "ambiguous local time (clock change)", "local time does not exist (clock change)"], "")
            utc[naive] = amb.where(non.notna()).dt.tz_convert("UTC")
        else:
            reason[naive] = "timestamp has no UTC offset"
    reason[(reason == "") & utc.isna()] = "unreadable timestamp"
    reason[(reason == "") & mins.isna()] = "missing interval_minutes"

    blank = df[col].str.strip().isin(["", "NA", "NaN", "nan", "null"])
    val = pd.to_numeric(df[col].where(~blank), errors="coerce")
    reason[(reason == "") & blank] = "blank reading (kept as a gap)"
    reason[(reason == "") & (val.isna() | ~np.isfinite(val.fillna(0)))] = "reading is not a number"

    if time_convention == "end":
        utc = utc - pd.to_timedelta(minutes, unit="min")
    good = utc.notna()
    off = good & ((utc.dt.minute * 60 + utc.dt.second) % (minutes * 60) != 0) & (reason == "")
    reason[off] = f"timestamp is not on a {minutes}-minute boundary"

    work = pd.DataFrame({"ts": utc, "v": val, "reason": reason, "source_row": df.index + 2})
    notes: list[str] = []
    ok = work[work.reason == ""]
    dup = ok.duplicated("ts", keep=False)
    conflict = dup & (ok.groupby("ts").v.transform("nunique") > 1)
    work.loc[conflict[conflict].index, "reason"] = "conflicting duplicate timestamp"
    same = ok[dup & ~conflict].duplicated("ts", keep="first")
    work.loc[same[same].index, "reason"] = "exact duplicate (first copy kept)"

    ok = work[work.reason == ""].sort_values("ts").copy()
    hours = minutes / 60
    if kind == "register":
        step = ok.ts.diff() == pd.Timedelta(f"{minutes}min")
        d = ok.v.diff()
        # The register value at an interval boundary closes the previous interval.
        for mask, why in ((~step, "register has no preceding reading to difference"),
                          (step & (d < 0), "register reset (interval energy unknown)")):
            work.loc[ok.index[mask], "reason"] = why
        ok["v"] = d
        ok = ok[step & (d >= 0)]
        ok["ts"] = ok.ts - pd.Timedelta(f"{minutes}min")
        ok["kw"] = ok.v / hours
        notes.append("Cumulative register differenced; the interval at each reset was dropped.")
    elif kind == "energy":
        if len(ok) >= 8 and ok.v.is_monotonic_increasing and ok.v.iloc[-1] / hours > ac_limit_kw * 1.2:
            raise ImportProblem("cumulative_register", "ac_energy_kwh only ever increases and implies more power than the inverters can deliver. "
                                "It looks like a cumulative register. Map it to cumulative_kwh and convert it explicitly.")
        ok["kw"] = ok.v / hours
        notes.append(f"Energy converted to mean power: kW = kWh / {hours:g} h.")
    else:
        ok["kw"] = ok.v
    out = ok.set_index("ts")[["kw", "source_row"]].sort_index()
    out["minutes"] = minutes
    out["status"] = np.where((out.kw > ac_limit_kw * 1.1) | (out.kw < -0.02 * ac_limit_kw), "implausible", "ok")
    n_bad = int((out.status == "implausible").sum())
    if n_bad:
        notes.append(f"{n_bad} readings are outside -2% to 110% of the AC limit. They are kept, flagged and excluded from comparisons.")
    rej = work[work.reason != ""]
    rejected = [{"row": int(r.source_row), "timestamp": str(text.loc[i])[:40], "value": str(df.at[i, col])[:40], "reason": r.reason}
                for i, r in rej.iterrows()]
    if out.empty:
        first = rejected[0]["reason"] if rejected else "no rows"
        raise ImportProblem("no_valid_rows", f"No row could be accepted. First reason: {first}.")
    return ParsedMeter(out, rejected, notes, kind, len(df))


def _bin(df: pd.DataFrame, cols: list[str], src: int, dst: int, valid: pd.Series) -> pd.DataFrame:
    """Mean over dst-minute bins; a bin is valid only when every source interval in it is valid."""
    need = dst // src
    d = df.loc[valid, cols]
    g = d.groupby(d.index.floor(f"{dst}min"))
    out = g.mean()
    out["n"] = g.size()
    return out.assign(complete=out.n == need)


def align(meter: pd.DataFrame, weather: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> tuple[pd.DataFrame, int]:
    """Join both feeds on the coarser interval. Mean kW over equal parts conserves energy (kWh = kW x h).

    Partial bins are not scaled up: they become 'partial_meter' and are excluded from comparisons.
    """
    m_min, w_min = int(meter.minutes.iloc[0]), int(weather.minutes.iloc[0])
    dst = max(m_min, w_min)
    if dst % m_min or dst % w_min:
        raise ValueError(f"Intervals of {m_min} and {w_min} minutes cannot be aligned without splitting readings.")
    meter = meter[(meter.index >= start) & (meter.index < end)]
    weather = weather[(weather.index >= start) & (weather.index < end)]
    grid = pd.date_range(start.ceil(f"{dst}min"), end - pd.Timedelta(f"{dst}min"), freq=f"{dst}min")
    out = pd.DataFrame(index=grid)
    m = _bin(meter, ["kw"], m_min, dst, meter.status == "ok")
    out["measured_kw"] = m.kw.where(m.complete).reindex(grid)
    out["meter_n"] = m.n.reindex(grid).fillna(0).astype(int)
    bad = meter.index[meter.status == "implausible"].floor(f"{dst}min")
    wc = [c for c in ("ghi", "dni", "dhi", "temp_air", "wind_speed", "clearsky_ghi") if c in weather]
    w = _bin(weather, wc, w_min, dst, weather.ghi.notna())
    out[wc] = w[wc].where(w.complete).reindex(grid)
    out["meter_status"] = np.select(
        [out.index.isin(bad), out.measured_kw.notna(), out.meter_n > 0], ["implausible", "ok", "partial"], "missing")
    return out, dst


def safe_cell(v):
    """Neutralise spreadsheet formulas in exported text cells."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v
