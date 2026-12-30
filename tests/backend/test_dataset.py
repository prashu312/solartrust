"""The verified package, its units and timestamps, and the three physics pipelines."""
import contextlib
import io
import zipfile

import numpy as np
import pandas as pd
import pytest
from app import hourly, ml, pipelines, zoo
from app.studies import Context

SITE = pipelines.Site(latitude=38.996306, longitude=-122.134111, dc_kwp=892.8, ac_limit_kw=706, tilt=25, azimuth=180)


@pytest.fixture(scope="module")
def d():
    return hourly.load_complete()


@pytest.fixture(scope="module")
def ctx(d):
    return Context(SITE, d, hourly.TZ, hourly.load_holdout())


def test_every_checksum_matches():
    v = hourly.verify_package()
    assert v["files_ok"] == v["files"] == 62 and v["package_matches_pin"]


def test_changed_package_and_unsafe_paths_are_refused(tmp_path):
    raw = bytearray(hourly.package_path().read_bytes())
    raw[len(raw) // 2] ^= 1
    (tmp_path / "bad.zip").write_bytes(raw)
    with contextlib.suppress(hourly.PackageError, zipfile.BadZipFile):
        assert not hourly.verify_package(tmp_path / "bad.zip")["package_matches_pin"]
    with zipfile.ZipFile(tmp_path / "evil.zip", "w") as z:
        z.writestr("../outside.txt", "x")
    with pytest.raises(hourly.PackageError):
        hourly.open_package(tmp_path / "evil.zip")


def test_acceptance_counts(d):
    a = hourly.acceptance(d)
    assert {k: a[k] for k in hourly.EXPECTED} == hourly.EXPECTED
    assert (a["hours"], a["matched"], a["strict"], a["zero_ac_sunny"], a["over_nominal"]) == (35064, 21934, 15986, 27, 671)
    for y, want in hourly.EXPECTED_YEARS.items():
        got = a["years"][y] if y in a["years"] else a["years"][str(y)]
        assert tuple(got[k] for k in ("hours", "meter", "poa", "matched", "strict")) == tuple(want)


def test_reference_day(d):
    day = d[d.index.tz_convert(hourly.TZ).strftime("%Y-%m-%d") == "2019-06-15"]
    assert len(day) == 24 and day.actual_ac_kw.sum() == pytest.approx(4794.24, abs=.01)


def test_utc_index_is_continuous_and_unique(d):
    assert str(d.index.tz) == "UTC" and d.index.is_unique and (np.diff(d.index.asi8) == np.diff(d.index.asi8)[0]).all()
    assert d.index[0] == pd.Timestamp("2019-01-01T08:00Z")


def test_spring_and_autumn_clock_change(d):
    n = pd.Series(1, d.index).groupby(d.index.tz_convert(hourly.TZ).strftime("%Y-%m-%d")).sum()
    assert n["2019-03-10"] == 23 and n["2019-11-03"] == 25 and n["2019-06-15"] == 24


def test_independent_rederivation_from_originals(d):
    r = hourly.rederive()
    for c in ("actual_ac_kw", "ground_poa_wm2", "ground_temp_c", "ground_wind_ms", "nasa_ghi_wh_m2", "nsrdb_ghi_wm2"):
        assert (r[c].isna() == d[c].isna()).all(), c
        assert np.nanmax(np.abs(r[c] - d[c])) < 1e-3, c


def test_missing_stays_missing(d):
    assert d.actual_ac_kw.isna().sum() == 35064 - 35007 and d.ground_poa_wm2.isna().sum() == 35064 - 22143


def test_flagged_nsrdb_hours_are_identified(d):
    f = hourly.strict(d)
    assert f.sum() == 15986 and (d.loc[f, ["nsrdb_fill_0min", "nsrdb_fill_30min", "nsrdb_fill_60min"]] == 0).all().all()


def test_measured_plane_irradiance_is_never_transposed(d):
    assert np.allclose(pipelines.source_poa(SITE, d, "ground").dropna(), d.ground_poa_wm2.dropna().clip(lower=0))


def test_satellite_transposition_is_physical(d):
    x = d["2019-06-15T14:00Z":"2019-06-16T04:00Z"]
    for s in ("nasa", "nsrdb"):
        poa = pipelines.source_poa(SITE, x, s)
        assert (poa >= 0).all() and 700 < poa.max() < 1200
    flat = pipelines.source_poa(SITE.but(tilt=0), x, "nsrdb")
    day = x.nsrdb_ghi_wm2 > 100
    assert np.allclose(flat[day], x.nsrdb_ghi_wm2[day], rtol=.06)


def test_power_never_exceeds_limit_and_heat_reduces_it(d):
    p = pipelines.power(SITE, pd.Series([0, 500, 1400.]), pd.Series([20, 20, 20.]), pd.Series([2, 2, 2.]))
    assert p.ac_kw.max() <= 706 and p.ac_kw.iloc[0] == pytest.approx(0, abs=1e-6)
    hot = pipelines.power(SITE, pd.Series([500.]), pd.Series([40.]), pd.Series([2.]))
    assert hot.dc_kw.iloc[0] < p.dc_kw.iloc[1]


@pytest.mark.parametrize("source", pipelines.SOURCES)
def test_models_get_only_their_own_source(source):
    cols = zoo.features(source, "hybrid")
    others = [s for s in pipelines.SOURCES if s != source]
    assert not [c for c in cols for s in others if s in c] and not [c for c in cols if "actual" in c or "measured" in c]


def test_target_leakage_is_refused():
    for c in ("actual_ac_kw", "actual_energy_kwh", "measured_kw", *list(hourly.TARGET_DERIVED)[:3]):
        with pytest.raises(ValueError):
            zoo.check_features([c], "nsrdb")
    with pytest.raises(ValueError):
        zoo.check_features(["ground_poa_wm2"], "nsrdb")


def test_chronological_split_has_no_overlap(ctx):
    parts = [zoo.period(ctx.f, k, hourly.TZ).index for k in ("train", "validation", "calibration", "test", "unseen")]
    assert all(a.max() < b.min() for a, b in zip(parts, parts[1:])) and all(len(p) for p in parts)


def test_sources_are_scored_on_identical_hours(ctx):
    p = ctx.f[zoo.paired(ctx.f)]
    assert p[["actual_ac_kw", "physics_ground", "physics_nasa", "physics_nsrdb"]].notna().all().all()


def test_same_seed_same_model(ctx):
    tr, va = (zoo.period(ctx.pairs, k, hourly.TZ) for k in ("train", "validation"))
    a, b = (zoo.fit("hybrid_xgboost", "nsrdb", tr, va, 706, seed=5).predict(va) for _ in range(2))
    assert np.array_equal(a, b) and a.min() >= 0 and a.max() <= 706


def test_metrics_by_hand_and_bootstrap_repeats():
    m = zoo.metrics(np.array([0., 10, 20]), np.array([1., 8, 23]), 100)
    assert m["mae"] == pytest.approx(2) and m["rmse"] == pytest.approx((14 / 3) ** .5) and m["bias"] == pytest.approx(2 / 3)
    r = np.random.default_rng(0)
    a, b, day = r.random(2400), r.random(2400) + .5, np.repeat(pd.date_range("2022-01-01", periods=100), 24)
    x, y = (zoo.block_bootstrap(a, b, day, n=300, seed=3) for _ in range(2))
    assert x == y and x["ci"][0] < x["difference"] < x["ci"][1]


def test_conformal_reaches_its_level():
    r = np.random.default_rng(1)
    p = r.uniform(50, 600, 6000)
    y = np.clip(p + r.normal(0, 30, 6000), 0, 706)
    t = zoo.conformal(y[:3000], p[:3000], .9)
    lo, hi = zoo.interval(p[3000:], t, 706)
    assert .87 < ((y[3000:] >= lo) & (y[3000:] <= hi)).mean() < .93


@pytest.mark.parametrize("gap", [None, "missing", "partial"])
def test_window_error_uses_consecutive_dates(gap):
    i = pd.date_range("2021-01-01", periods=48 * 200, freq="30min", tz="UTC")
    f = pd.DataFrame({"measured_kw": 100.0}, index=i)
    if gap == "missing":
        f = f[(f.index < "2021-04-01") | (f.index >= "2021-04-04")]
    if gap == "partial":
        f = f[~((f.index >= "2021-04-01T06:00Z") & (f.index < "2021-04-02"))]
    e = ml.window_error(f, np.full(len(f), 100.0), "UTC")
    assert all(v == pytest.approx([1, 1]) for v in e.values()) and "7" in e


def test_new_package_upload_is_not_duplicated(client):
    r = client.post("/api/v1/datasets/import-package?plant_id=1", files={"file": ("p.zip", hourly.package_path().read_bytes())})
    assert r.status_code in (200, 201) and r.json()["duplicate"]
    assert client.post("/api/v1/datasets/import-package?plant_id=1", files={"file": ("p.zip", b"PK nonsense")}).status_code == 422
    c = pd.read_csv(io.BytesIO(client.get("/api/v1/datasets/1/export.csv?subset=strict").content))
    assert len(c) == 15986
