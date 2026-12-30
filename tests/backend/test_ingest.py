import pandas as pd
import pytest
from app.ingest import ImportProblem, align, parse_meter_csv, safe_cell
from conftest import SAMPLES

KW = {"tz": "Asia/Kolkata", "ac_limit_kw": 80}


def csv(*rows, head="timestamp,interval_minutes,ac_power_kw"):
    return "\n".join([head, *rows]).encode()


def code(raw, **k):
    with pytest.raises(ImportProblem) as e:
        parse_meter_csv(raw, **{**KW, **k})
    return e.value.code


def reasons(r):
    return [x["reason"] for x in r.rejected]


def test_power_and_energy_files_agree():
    a = parse_meter_csv((SAMPLES / "valid_power.csv").read_bytes(), **KW)
    b = parse_meter_csv((SAMPLES / "valid_energy.csv").read_bytes(), **KW)
    assert not a.rejected and not b.rejected and len(a.readings) == 288
    assert (a.readings.kw - b.readings.kw).abs().max() < 1e-3


def test_whole_file_errors():
    assert code((SAMPLES / "invalid_mixed_units.csv").read_bytes()) == "mixed_units"
    assert code((SAMPLES / "cumulative_register_with_reset.csv").read_bytes()) == "cumulative_register"
    assert code(csv("2024-01-15T10:00:00+05:30,7,5")) == "unsupported_interval"
    assert code(b"a,b\n1,2") == "missing_timestamp"
    assert code(b"") == "unreadable_csv"
    assert code(b"timestamp,interval_minutes,ac_power_kw\n") == "empty_file"
    assert code(b"x" * (8 * 1024 * 1024 + 1)) == "file_too_large"


def test_disguised_register_is_refused():
    rows = [f"2024-01-15T{8 + i // 4:02d}:{i % 4 * 15:02d}:00+05:30,15,{5000 + i * 10}" for i in range(16)]
    assert code(csv(*rows, head="timestamp,interval_minutes,ac_energy_kwh")) == "cumulative_register"


def test_row_reasons():
    r = parse_meter_csv((SAMPLES / "invalid_rows.csv").read_bytes(), **KW)
    got = reasons(r)
    assert got == ["timestamp has no UTC offset", "reading is not a number", "blank reading (kept as a gap)", "conflicting duplicate timestamp",
                   "conflicting duplicate timestamp", "timestamp is not on a 15-minute boundary"]
    assert [x["row"] for x in r.rejected] == [3, 4, 5, 6, 7, 9]
    assert (r.readings.status == "implausible").sum() == 1


def test_register_conversion_and_reset():
    r = parse_meter_csv((SAMPLES / "cumulative_register_with_reset.csv").read_bytes(), convert_register=True, **KW)
    assert reasons(r) == ["register has no preceding reading to difference", "register reset (interval energy unknown)"]
    src = parse_meter_csv((SAMPLES / "valid_power.csv").read_bytes(), **KW).readings.kw
    j = r.readings.kw.to_frame("reg").join(src.shift(-1, freq="15min").rename("src"))
    assert len(r.readings) == 286 and (j.reg - j.src).abs().max() < 0.01


def test_interval_end_labels_shift_back():
    r = parse_meter_csv(csv("2024-01-15T10:15:00+05:30,15,5"), time_convention="end", **KW)
    assert r.readings.index[0] == pd.Timestamp("2024-01-15T04:30Z")


def test_daylight_saving_local_times():
    rows = ["2022-11-06T00:45:00,15,0", "2022-11-06T01:15:00,15,0", "2022-11-06T02:00:00,15,0", "2022-03-13T02:30:00,15,0", "2022-03-13T03:00:00,15,0"]
    r = parse_meter_csv(csv(*rows), tz="America/Los_Angeles", ac_limit_kw=80, naive_local=True)
    assert reasons(r) == ["ambiguous local time (clock change)", "local time does not exist (clock change)"]
    assert pd.Timestamp("2022-11-06T10:00Z") in r.readings.index and pd.Timestamp("2022-03-13T10:00Z") in r.readings.index


def test_offsets_disambiguate_the_repeated_hour():
    r = parse_meter_csv(csv("2022-11-06T01:15:00-07:00,15,1", "2022-11-06T01:15:00-08:00,15,2"), tz="America/Los_Angeles", ac_limit_kw=80)
    assert len(r.readings) == 2


def test_exact_duplicates_keep_one():
    r = parse_meter_csv(csv("2024-01-15T10:00:00+05:30,15,5", "2024-01-15T10:00:00+05:30,15,5"), **KW)
    assert len(r.readings) == 1 and reasons(r) == ["exact duplicate (first copy kept)"]


def test_mapping():
    raw = csv("2024-01-15T10:00:00+05:30,5", head="When,Power")
    r = parse_meter_csv(raw, mapping={"timestamp": "When", "ac_power_kw": "Power"}, default_minutes=15, **KW)
    assert r.readings.kw.iloc[0] == 5
    assert code(raw, mapping={"timestamp": "Nope"}) == "mapping_error"


def test_alignment_conserves_energy_and_flags_partial_bins():
    ix = pd.date_range("2024-01-15T04:00Z", periods=8, freq="15min")
    m = pd.DataFrame({"kw": [10, 20, 30, 40, 50, 60, 70, 80.], "minutes": 15, "status": "ok"}, index=ix)
    w = pd.DataFrame({"ghi": [500., 600.], "minutes": 60}, index=ix[::4])
    end = ix[-1] + pd.Timedelta("15min")
    f, n = align(m, w, ix[0], end)
    assert n == 60 and f.measured_kw.tolist() == [25, 65]
    assert f.measured_kw.sum() * 1 == pytest.approx(m.kw.sum() * .25)
    f, _ = align(m.drop(ix[1]), w, ix[0], end)
    assert f.meter_status.tolist() == ["partial", "ok"] and pd.isna(f.measured_kw.iloc[0])
    z = m.copy()
    z["kw"] = 0.0
    f, _ = align(z.iloc[4:], w, ix[0], end)
    assert f.meter_status.tolist() == ["missing", "ok"] and f.measured_kw.iloc[1] == 0


def test_formula_cells_are_neutralised():
    assert safe_cell("=1+1") == "'=1+1" and safe_cell("ok") == "ok" and safe_cell(-3) == -3
