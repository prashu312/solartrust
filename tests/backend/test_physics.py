import numpy as np
import pandas as pd
import pytest
from app import analysis
from app.physics import PlantSpec, energy_summary, expected_from_weather

SPEC = PlantSpec(latitude=12.97, longitude=77.59, dc_kwp=100, ac_limit_kw=80, tilt=13, azimuth=180)


def noon(ghi, dni, dhi, t="2024-01-15T06:45Z", temp=25.0):
    return pd.DataFrame({"ghi": [ghi], "dni": [dni], "dhi": [dhi], "temp_air": [temp], "wind_speed": [2.0]}, index=pd.DatetimeIndex([pd.Timestamp(t)]))


def test_worked_example():
    """Four 15-minute readings: 80 kW expected, 60 kW measured."""
    exp, meas = sum([80 * 0.25] * 4), sum([60 * 0.25] * 4)
    s = energy_summary(exp, meas, 3.0)
    assert (s["expected_kwh"], s["measured_kwh"]) == (80, 60)
    assert s["relative_gap_pct"] == pytest.approx(25)
    assert s["revenue_exposure"] == pytest.approx(60)


def test_surplus_has_signed_gap_but_no_shortfall():
    s = energy_summary(60, 80, 3.0)
    assert s["signed_gap_kwh"] == -20 and s["shortfall_kwh"] == 0 and s["revenue_exposure"] == 0


def test_missing_tariff_is_unavailable_not_zero():
    assert energy_summary(80, 60, None)["revenue_exposure"] is None


def test_zero_expected_has_no_percentage():
    assert energy_summary(0, 0, 1)["relative_gap_pct"] is None


def test_clipping_at_ac_limit():
    r = expected_from_weather(noon(1000, 900, 120, temp=5), PlantSpec(**{**SPEC.as_dict(), "dc_kwp": 160}), 30).iloc[0]
    assert r.ac_kw == pytest.approx(80) and r.clipped


def test_dc_power_follows_pvwatts_by_hand():
    r = expected_from_weather(noon(700, 600, 200), SPEC, 30).iloc[0]
    dc = r.poa_effective / 1000 * 100 * (1 - 0.0044 * (r.cell_temp - 25))
    assert r.dc_before_loss_kw == pytest.approx(dc, rel=1e-6)
    assert r.dc_kw == pytest.approx(dc * (1 - SPEC.total_loss()), rel=1e-6)


def test_losses_multiply_once():
    assert SPEC.total_loss() == pytest.approx(1 - .98 * .99 * .98 * .98 * .995 * .985 * .99)


def test_night_is_zero_and_cloud_lowers_expectation():
    assert expected_from_weather(noon(0, 0, 0, "2024-01-15T20:00Z"), SPEC, 30).ac_kw.iloc[0] == 0
    clear, cloudy = (expected_from_weather(noon(*x), SPEC, 30).ac_kw.iloc[0] for x in ((800, 800, 100), (200, 0, 200)))
    assert cloudy < clear * 0.4


def test_components_estimated_when_only_ghi():
    w = noon(700, np.nan, np.nan)
    assert 20 < expected_from_weather(w, SPEC, 30).ac_kw.iloc[0] < 80


def test_missing_irradiance_stays_missing():
    assert np.isnan(expected_from_weather(noon(np.nan, np.nan, np.nan), SPEC, 30).ac_kw.iloc[0])


def test_physics_independent_of_measured():
    ix = pd.date_range("2024-01-15T04:00Z", periods=16, freq="15min")
    w = pd.DataFrame({"ghi": 600.0, "dni": 500.0, "dhi": 150.0, "temp_air": 25.0, "wind_speed": 1.0, "minutes": 15}, index=ix)
    out = []
    for kw in (5.0, 70.0):
        m = pd.DataFrame({"kw": kw, "minutes": 15, "status": "ok"}, index=ix)
        out.append(analysis.build_frame(m, w, SPEC, ix[0], ix[-1] + pd.Timedelta("15min"))[0].physics_kw)
    pd.testing.assert_series_equal(*out)


def test_injection_changes_a_copy():
    ix = pd.date_range("2024-01-15T04:00Z", periods=8, freq="15min")
    m = pd.DataFrame({"kw": 40.0, "minutes": 15, "status": "ok"}, index=ix)
    keep = m.copy(deep=True)
    c, log = analysis.inject(m, [{"kind": "reduction", "percent": 30, "start": ix[2], "end": ix[6]}])
    pd.testing.assert_frame_equal(m, keep)
    assert c.kw.tolist() == [40, 40, 28, 28, 28, 28, 40, 40]
    assert log[0]["rows_changed"] == 4 and log[0]["energy_before_kwh"] - log[0]["energy_after_kwh"] == pytest.approx(12)
    gone, _ = analysis.inject(m, [{"kind": "missing", "start": ix[0], "end": ix[2]}])
    assert len(gone) == 6
