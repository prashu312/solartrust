import json

import numpy as np
import pandas as pd
import pytest
from app import analysis, ml, realcase
from app import events as ev
from conftest import ROOT


def frame(low, day_len=8, status=None):
    """`low` marks low intervals; every day has day_len lit intervals followed by 4 dark ones."""
    n = len(low)
    ix = pd.date_range("2024-01-01T00:00Z", periods=n, freq="30min")
    lit = np.array([i % (day_len + 4) < day_len for i in range(n)])
    st = np.array(status or ["ok"] * n, object)
    f = pd.DataFrame({"physics_kw": np.where(lit, 100., 0), "measured_kw": np.where(np.array(low, bool), 50., 100.), "lit": lit, "meter_status": st}, index=ix)
    f["comparable"] = f.meter_status == "ok"
    f["alertable"] = f.lit & f.comparable
    return f


def spans(f):
    return ev.group_events(f, ev.rule_masks(f)["fixed_pct"])


def test_three_in_a_row_needed():
    assert spans(frame([0, 1, 1, 0, 0, 0, 0, 0])) == []
    assert spans(frame([0, 1, 1, 1, 0, 0, 0, 0])) == [(1, 3, 3)]


def test_dusk_plus_dawn_is_not_three_in_a_row():
    low = [0] * 6 + [1, 1] + [0] * 4 + [1] + [0] * 7
    assert spans(frame(low)) == []


def test_multi_day_outage_is_one_event():
    low = [0, 0, 1, 1, 1, 1, 1, 1] + [0] * 4 + [1] * 8 + [0] * 4 + [1, 1, 0, 0, 0, 0, 0, 0]
    assert spans(frame(low)) == [(2, 19, 4)]      # the last day has only two low intervals, so it is trimmed


def test_gap_breaks_a_run_and_is_reported():
    st = ["ok", "ok", "missing", "ok", "ok"] + ["ok"] * 3
    f = frame([1, 1, 1, 1, 1, 0, 0, 0], status=st)
    assert spans(f) == []
    assert [g["intervals"] for g in ev.sensor_gaps(f, 30)] == [1]


def test_zero_output_with_zero_bound_is_inconclusive():
    f = frame([0] * 8)
    f["measured_kw"], f["ml_lo"] = 0., [50., 50, 0, 50, 50, 50, 50, 50]
    assert ev.rule_masks(f)["ml_band"].tolist()[:4] == [1, 1, -1, 1]
    assert ev.group_events(f, ev.rule_masks(f)["ml_band"]) == [(0, 7, 3)]


@pytest.fixture(scope="module")
def real():
    m, (w, _) = realcase.load_meter(), realcase.load_weather()
    s, e = pd.Timestamp("2019-01-01", tz=realcase.TZ).tz_convert("UTC"), pd.Timestamp("2023-01-01", tz=realcase.TZ).tz_convert("UTC")
    f, _ = analysis.build_frame(m.readings, w, realcase.SPEC, s, e)
    return m, f


def test_real_case_import(real):
    m, _ = real
    assert len(m.rejected) == 16 and {r["reason"] for r in m.rejected} == {"ambiguous local time (clock change)"}


def test_features_exclude_target():
    assert not [c for c in ml.FEATURES if "measured" in c or "meter" in c]


def test_training_never_sees_later_data(real):
    _, f = real
    tz, lim = realcase.TZ, realcase.SPEC.ac_limit_kw
    a = ml.train(f, tz, lim, realcase.SPLIT)
    g = f.copy()
    g.loc[g.index >= pd.Timestamp("2022-01-01", tz=tz), "measured_kw"] = 1.0
    b = ml.train(g, tz, lim, realcase.SPLIT)
    x = f["2022-06-01":"2022-06-07"]
    pa = ml.predict(a["model"], x, tz, lim)
    np.testing.assert_array_equal(pa, ml.predict(b["model"], x, tz, lim))
    assert a["band_ml"] == b["band_ml"]
    assert np.nanmin(pa) >= 0 and np.nanmax(pa) <= lim


def test_outages_are_not_training_examples(real):
    _, f = real
    keep, ex = ml.training_mask(f["2022-02-01":"2022-03-31"], realcase.TZ)
    assert not keep["2022-02-20":"2022-03-05"].loc[lambda s: f.alertable.reindex(s.index)].any() and ex["daytime_zero_output"] > 200


def test_insufficient_history(real):
    _, f = real
    with pytest.raises(ml.InsufficientData, match="180"):
        ml.train(f["2019-01-01":"2019-04-01"], realcase.TZ, 706, {**realcase.SPLIT, "train_end": "2019-03-01", "cal_end": "2019-04-01"})


def test_published_metrics_reproduce(client):
    """The numbers in docs and README come from docs/model_evaluation.json; the seeded model must match it."""
    want = json.loads((ROOT / "docs/model_evaluation.json").read_text())
    p = client.get("/api/v1/plants").json()[0]
    got = client.get(f"/api/v1/runs/{p['runs'][0]['id']}/model").json()["evaluation"]
    for m in ("physics", "ml"):
        for k in ("mae_kw", "rmse_kw", "bias_kw", "coverage_pct"):
            assert got["excluding_labelled_outage"][m][k] == pytest.approx(want["excluding_labelled_outage"][m][k], abs=0.02), (m, k)
    assert got["observed_alert_frequency"]["ml_band"] == want["observed_alert_frequency"]["ml_band"]
    assert got["labelled_outages"][0]["rules"]["ml_band"]["detected"]
