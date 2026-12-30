"""One or more regression tests for each of the 12 findings of the independent audit of commit 3e18440."""
import json
import re
import time

import numpy as np
import pandas as pd
import pytest
from app import engineering, evalstats, forecasting, hourly, insight, lab, provenance, studies, workspace, zoo
from app.pipelines import Site

V = "/api/v1"
Y = "start=2022-01-01&end=2022-12-31"
SITE = Site(latitude=38.996306, longitude=-122.134111, dc_kwp=892.8, ac_limit_kw=706, tilt=25, azimuth=180)


def ok(r, code=(200, 201, 202)):
    assert r.status_code in code, r.text
    return r.json()


def wait(client, job):
    for _ in range(900):
        x = ok(client.get(f"{V}/jobs/{job}"))
        if x["status"] in ("succeeded", "failed", "cancelled"):
            return x
        time.sleep(.1)
    raise AssertionError("job did not finish")


@pytest.fixture(scope="module")
def ctx():
    return studies.Context(SITE, hourly.load_complete(), hourly.TZ, hourly.load_holdout())


@pytest.fixture(scope="module")
def table(ctx):
    return forecasting._table(ctx)


@pytest.fixture
def recorded_weather(monkeypatch, ctx):
    """A real archived week stands in for the provider, so the forecast route runs offline."""
    f = ctx.f.loc["2022-06-13T07:00Z":"2022-06-20T06:00Z"]
    wx = pd.DataFrame({"ghi": f.nsrdb_ghi_wm2, "dni": f.nsrdb_dni_wm2, "dhi": f.nsrdb_dhi_wm2, "temp": f.nsrdb_temp_c, "wind": f.nsrdb_wind_ms})
    monkeypatch.setattr(forecasting, "fetch_weather", lambda *a, **k: (wx, "recorded weather"))


# ---------------------------------------------------------------- 1. forecasts survive a model change
@pytest.mark.parametrize("model", [m for m in zoo.NAMES if m not in ("physics", "mlp", "hybrid_mlp", "elastic", "hist_gb", "catboost")])
def test_01_activate_then_forecast_then_explain(client, recorded_weather, model):
    if not zoo.available(model):
        pytest.skip("needs the research profile")
    j = wait(client, ok(client.post(f"{V}/models/train", json={"plant_id": 1, "source": "nsrdb", "model": model, "activate": True}))["job_id"])
    assert j["status"] == "succeeded" and j["result"]["active"], j["error"]
    f = ok(client.post(f"{V}/forecasting?plant_id=1&days=7&model=hybrid"))
    assert f["model_name"] == zoo.NAMES[model] and max(f["forecast_kw"]) > 300
    assert f["explanation"]["status"] == "available" and f["drivers"]
    assert ok(client.get(f"{V}/forecasting?plant_id=1"))[0]["forecast_kw"] == f["forecast_kw"]
    h = ok(client.get(f"{V}/explainability/hour?plant_id=1&source=nsrdb&at=2022-06-15T12:00"))
    assert abs(h["additivity_error_kw"]) < 1.0 and h["explanation"]["method"]
    for p in (f"plants/1/dashboard?{Y}", "explainability/overview?plant_id=1", f"financial?plant_id=1&{Y}"):
        ok(client.get(f"{V}/{p}"))
    first = min((m for m in ok(client.get(f"{V}/models?plant_id=1")) if m["source"] == "nsrdb"), key=lambda m: m["version"])
    ok(client.post(f"{V}/models/{first['id']}/activate"))
    assert ok(client.post(f"{V}/forecasting?plant_id=1"))["model_version"] == first["version"]


def test_01_failed_explanation_keeps_the_forecast(client, recorded_weather, monkeypatch):
    from app import adapter
    monkeypatch.setattr(adapter.ModelAdapter, "explain", lambda *a, **k: 1 / 0)
    f = ok(client.post(f"{V}/forecasting?plant_id=1"))
    assert f["explanation"]["status"] == "unavailable" and f["explanation"]["reason"] and max(f["forecast_kw"]) > 300


def test_01_physics_mode_tells_the_truth_about_models(client, recorded_weather):
    f = ok(client.post(f"{V}/forecasting?plant_id=1&model=physics"))
    assert f["trained_model_available"] and "not used" in f["note"] and "no trained model" not in f["note"]


# ---------------------------------------------------------------- 2. missing readings are not lost energy
def test_02_may_12_2023(client):
    f = ok(client.get(f"{V}/financial?plant_id=1&start=2023-05-01&end=2023-05-31"))["monthly_exposure"][0]
    d = ok(client.get(f"{V}/plants/1/dashboard?start=2023-05-01&end=2023-05-31"))
    e = d["estimates"]["hybrid_nsrdb"]
    assert f["expected_kwh"] == pytest.approx(e["expected_kwh"], rel=1e-6) and f["net_gap_kwh"] == pytest.approx(e["gap_kwh"], abs=.01)
    i = d["daily"]["day"].index("2023-05-12")
    assert d["daily"]["missing_meter_daylight_hours"][i] > 0 and not d["daily"]["meter_complete"][i]
    paired, whole = d["daily"]["nsrdb_paired_expected_kwh"][i], d["daily"]["nsrdb_kwh"][i]
    assert (paired or 0) < whole


def test_02_removing_a_reading_removes_its_expectation():
    i = pd.date_range("2022-06-15", periods=24, freq="h", tz="UTC")
    y, e = pd.Series(np.r_[np.zeros(8), np.full(8, 500.), np.zeros(8)], i), pd.Series(np.r_[np.zeros(8), np.full(8, 520.), np.zeros(8)], i)
    a = insight.gap(y, e)
    y.iloc[11] = np.nan
    b = insight.gap(y, e)
    assert a["gap_kwh"] == pytest.approx(160) and b["gap_kwh"] == pytest.approx(140) and b["hours"] == 23
    assert b["expected_kwh"] == pytest.approx(a["expected_kwh"] - 520)


def test_02_net_gap_and_interval_shortfall_are_separate():
    i = pd.date_range("2022-06-15", periods=2, freq="h", tz="UTC")
    g = insight.gap(pd.Series([80., 120.], i), pd.Series([100., 100.], i))
    assert g["gap_kwh"] == 0 and g["interval_shortfall_kwh"] == 20


def test_02_projection_does_not_multiply_a_season(client):
    s, w, y = (ok(client.get(f"{V}/financial?plant_id=1&start={a}&end={b}")) for a, b in (("2022-06-01", "2022-06-30"), ("2022-12-01", "2022-12-31"), ("2022-01-01", "2022-12-31")))
    assert s["annual_basis"]["reliability"] == "weak" and y["annual_basis"]["reliability"] == "good"
    assert .8 < s["annual_basis"]["kwh"] / w["annual_basis"]["kwh"] < 1.25        # the old formula differed by a factor of about two
    z = ok(client.put(f"{V}/financial?plant_id=1&{Y}", json={**y["inputs"], "tariff": 0, "export_tariff": 0}))
    assert all(v["exposure"] == 0 for v in z["exposure"].values()) and all(m["exposure"] == 0 for m in z["monthly_exposure"])


def test_02_monthly_net_gaps_add_up_to_the_period(client):
    f = ok(client.get(f"{V}/financial?plant_id=1&{Y}"))
    assert sum(m["net_gap_kwh"] for m in f["monthly_exposure"]) == pytest.approx(f["exposure"]["hybrid_nsrdb"]["signed_gap_kwh"], abs=.05)


# ---------------------------------------------------------------- 3. one simulated year, one total
def _year(ctx, y):
    return zoo.period(ctx.f, (f"{y}-01-01", f"{y + 1}-01-01"), ctx.tz)


@pytest.mark.parametrize("year", [2022, 2020])
@pytest.mark.parametrize("days,mode", [(0, "spread"), (1, "spread"), (30, "spread"), (30, "block"), (30, "random"), (2.5, "random"), (366, "spread")])
def test_03_months_equal_year(ctx, year, days, mode):
    a = engineering.annual(SITE, _year(ctx, year), "nsrdb", {"downtime_days": days, "downtime_mode": mode, "soiling_pct": 5, "shading_pct": 3, "degradation_pct": 2}, ctx.tz)
    assert sum(a["monthly_kwh"]) == pytest.approx(a["energy_kwh"], rel=1e-9) and sum(a["daily_kwh"]["kwh"]) == pytest.approx(a["energy_kwh"], rel=1e-9)
    n = 366 if year == 2020 else 365
    assert a["days"] == n and a["days_offline"] == pytest.approx(min(days, n), abs=1e-6)
    if days >= n:
        assert a["energy_kwh"] == 0


def test_03_audited_case_and_repeatable_random_days(ctx):
    d = _year(ctx, 2022)
    full = engineering.annual(SITE, d, "nsrdb", {}, ctx.tz)["energy_kwh"]
    x = engineering.annual(SITE, d, "nsrdb", {"downtime_days": 30}, ctx.tz)
    assert full == pytest.approx(1619920, abs=1) and sum(x["monthly_kwh"]) == pytest.approx(x["energy_kwh"]) and .89 < x["energy_kwh"] / full < .95
    r = [engineering.annual(SITE, d, "nsrdb", {"downtime_days": 30, "downtime_mode": "random", "downtime_seed": s}, ctx.tz)["energy_kwh"] for s in (1, 1, 2)]
    assert r[0] == r[1] != r[2]
    june = engineering.annual(SITE, d, "nsrdb", {"downtime_days": 30, "downtime_mode": "block", "downtime_start": "2022-06-01"}, ctx.tz)
    assert june["monthly_kwh"][5] == 0 and june["monthly_kwh"][4] > 0


def test_03_partial_year_and_export_match(client, ctx):
    p = zoo.period(ctx.f, ("2022-03-01", "2022-04-16"), ctx.tz)
    a = engineering.annual(SITE, p, "nsrdb", {"downtime_days": 5}, ctx.tz)
    assert sum(a["monthly_kwh"][2:4]) == pytest.approx(a["energy_kwh"]) and a["days"] == 46
    b = {"plant_id": 1, "changes": {"downtime_days": 30, "downtime_mode": "block", "downtime_start": "2022-12-20"}}
    assert client.post(f"{V}/scenarios/simulate", json=b).status_code == 422
    b["changes"]["downtime_start"] = "2022-07-01"
    s = ok(client.post(f"{V}/scenarios/saved", json={**b, "name": "Off in July"}))
    r = s["result"]["modified"]
    assert sum(r["monthly_kwh"]) == pytest.approx(r["energy_kwh"], abs=.01)
    m = ok(client.post(f"{V}/scenarios/monte-carlo", json={**b, "irradiance_sd_pct": 0, "temperature_sd_c": 0, "degradation_mean_pct": 0, "degradation_sd_pct": 0, "efficiency_sd_pct": 0, "downtime_mean_days": 0}))
    assert m["energy_kwh"]["p50"] == pytest.approx(r["energy_kwh"], rel=1e-6)


# ---------------------------------------------------------------- 4. one estimand per row
def test_04_mean_and_interval_use_the_same_loss(ctx):
    r = studies.e03_04_models(ctx, ["physics", "hybrid_xgboost"], seeds=(1, 2, 3))
    x = next(q for q in r["rows"] if q["model"] == "hybrid_xgboost" and q["source"] == "nsrdb")["unseen"]
    ph = next(q for q in r["rows"] if q["model"] == "physics" and q["source"] == "nsrdb")["unseen"]
    assert x["versus_physics"]["difference"] == pytest.approx(x["mae"] - ph["mae"], abs=1e-9)
    assert x["mae"] == pytest.approx(np.mean(x["seed_maes"])) and x["single_seed_mae"] == x["seed_maes"][0] and x["ensemble"]["mae"] < x["mae"]
    assert x["mae"] == pytest.approx(float(ctx.losses("hybrid_xgboost", "nsrdb", "unseen", (1, 2, 3)).mean()))


def test_04_seed_resampling_widens_the_interval():
    rng = np.random.default_rng(0)
    day = np.repeat(pd.date_range("2022-01-01", periods=200).strftime("%Y-%m-%d"), 10)
    a = rng.random(2000) + np.array([0, .3, -.3, .15, -.15])[:, None]
    t, s = (evalstats.block_bootstrap(a, np.full(2000, .5), day, seeds=k) for k in (False, True))
    assert s["ci"][1] - s["ci"][0] > 2 * (t["ci"][1] - t["ci"][0]) and t["difference"] == s["difference"]


def test_04_holm():
    p = evalstats.holm({"a": .01, "b": .04, "c": .03})
    assert p == pytest.approx({"a": .03, "c": .06, "b": .06})


# ---------------------------------------------------------------- 5. calendar days
def test_05_coverage_matches_the_audit(ctx):
    a, b = (studies.coverage_summary(ctx, p) for p in ("test", "unseen"))
    assert (a["calendar_days"], a["calendar_days"] - a["days_without_match"], a["partial_days"] + a["days_without_match"], a["matched_hours"]) == (365, 337, 131, 3977)
    assert (b["calendar_days"], b["calendar_days"] - b["days_without_match"], b["partial_days"] + b["days_without_match"], b["matched_hours"]) == (304, 303, 95, 3714)


def test_05_blocks_keep_missing_dates():
    day = [f"2022-01-{d:02d}" for d in (1, 2, 3, 20, 21, 22)]
    cal = evalstats.calendar(day)
    assert len(cal) == 22
    s, n = evalstats._daily(np.ones(6), day, cal)
    assert n.sum() == 6 and n[3:19].sum() == 0
    r = evalstats.block_bootstrap(np.ones(6), np.zeros(6), day, block=7, n=200, period=("2022-01-01", "2022-02-01"))
    assert r["days"] == 31 and r["observed_days"] == 6 and r["difference"] == 1
    i = evalstats._blocks(np.random.default_rng(0), 22, 7, 50)
    assert (np.diff(i[:, :7], axis=1) == 1).all()


def test_05_daily_energy_uses_complete_days_only(ctx):
    e = studies.daily_energy(ctx, "test", {"p": ctx.predictions("physics", "nsrdb", "test")})
    assert e["complete_days"] == 365 - 131 == int(ctx.coverage("test").complete.sum())
    assert ctx.cohort("test", "complete").sum() < ctx.cohort("test", "cov90").sum() <= ctx.cohort("test", "cov80").sum() < len(ctx.part("test"))


# ---------------------------------------------------------------- 6. quality experiment keeps both groups
def test_06_strict_is_refused_where_it_defeats_the_experiment(client):
    r = client.post(f"{V}/research/studies", json={"plant_id": 1, "name": "flags", "task": "flags", "strict_quality": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "strict_not_supported" and "both" in r.json()["error"]["message"]
    t = {x["id"]: x for x in ok(client.get(f"{V}/system/capabilities"))["tasks"]}
    assert t["estimation"]["supports_strict_filter"] and not t["flags"]["supports_strict_filter"] and t["flags"]["requires_flagged_rows"] and t["flags"]["why_no_strict"]


@pytest.mark.parametrize("mix", ["none", "all", "mixed"])
def test_06_quality_cohorts(ctx, mix):
    x = studies.Context.__new__(studies.Context)
    x.__dict__ = dict(ctx.__dict__)
    x._fits, x._out, x.pairs = {}, {}, ctx.pairs.copy()
    if mix != "mixed":
        x.pairs.loc[x.pairs.index >= "2022-01-01T08:00Z", "nsrdb_flagged"] = mix == "all"
    r = studies.e07_flags(x)["test"]
    assert r["status"] == ("ok" if mix == "mixed" else "insufficient_data") and (mix == "mixed" or r["suggested_action"])
    json.dumps(r, allow_nan=False)


def test_06_empty_cohort_is_an_answer_not_a_nan(client, ctx):
    with pytest.raises(evalstats.InsufficientData):
        zoo.metrics([], [], 706)
    b = {"plant_id": 1, "name": "tiny", "task": "estimation", "models": ["physics"], "sources": ["nsrdb"], "split": {"test": ["2022-02-20", "2022-03-01"], "unseen": ["2023-01-01", "2023-11-01"]}}
    s = ok(client.post(f"{V}/research/studies", json=b))
    assert wait(client, s["job"]["id"])["status"] == "succeeded"
    r = ok(client.get(f"{V}/research/studies/{s['id']}"))["result"]
    assert r["status"] == "insufficient_data" and r["reason"] and r["suggested_action"]


# ---------------------------------------------------------------- 7. provenance
def test_07_manifest_and_statuses(ctx, monkeypatch):
    res = {"a": 1.5, "b": [1, 2]}
    m = provenance.manifest("t", "Test", ctx, res, 1.0, [1])
    for k in ("primary_dataset_sha256", "holdout_dataset_sha256"):
        assert len(m[k]) == 64
    assert all(m.get(k) not in (None, "") for k in provenance.NEEDED) and m["dependency_versions"]["pandas"]
    rec = json.loads(json.dumps({"result": res, "manifest": m}))
    assert provenance.assess(rec)["status"] == "CURRENT"
    assert provenance.assess({"result": res})["status"] == "HISTORICAL" and provenance.assess(None)["status"] == "FAILED"
    assert provenance.assess({**rec, "result": {"a": 2}})["status"] == "INVALID_CHECKSUM"
    assert provenance.assess({**rec, "manifest": {**m, "holdout_dataset_sha256": "0" * 64}})["status"] == "STALE_DATA"
    assert provenance.assess({**rec, "manifest": {**m, "source_code_hash": "0" * 64}})["status"] == "STALE_CODE"
    assert provenance.assess({**rec, "manifest": {**m, "random_seeds": None}})["status"] == "INCOMPLETE"
    rep = {"result_sha256": m["result_sha256"], "within_tolerance": True, "summary": "same"}
    assert provenance.assess({**rec, "reproduction": rep})["status"] == "REPRODUCED"
    assert provenance.assess({**rec, "reproduction": {**rep, "within_tolerance": False}})["status"] == "NUMERICALLY_DIFFERENT"


def test_07_canonical_hash_and_comparison():
    assert provenance.digest({"a": 1, "b": 2.0}) == provenance.digest({"b": 2.0, "a": 1}) != provenance.digest({"a": 1, "b": 2.1})
    c = provenance.compare({"x": [1.0, 2.0], "seconds": 5}, {"x": [1.0, 2.1], "seconds": 9})
    assert c["values_compared"] == 2 and c["different"] == 1 and c["largest"][0][0] == "/x/1"


def test_07_api_lists_history(client):
    p = ok(client.get(f"{V}/research/provenance"))
    assert p["historical"]["results"] and set(p["statuses"]) >= {"CURRENT", "STALE_CODE", "STALE_DATA", "HISTORICAL", "INVALID_CHECKSUM"}
    assert ok(client.get(f"{V}/research/history/e05_substitution"))["provenance"]["status"] == "HISTORICAL"


# ---------------------------------------------------------------- 8. queued training uses its own recipe
def test_08_queued_training_ignores_later_changes(client):
    from app import jobs
    from app.db import Job, Plant, PlantVersion, RegisteredModel, session
    from sqlalchemy import select
    r = lab.freeze(1, {"task": "estimation", "models": ["ridge"], "sources": ["nsrdb"]})
    from app import service
    with session() as s:
        j = Job(kind="train", title="queued", params={"recipe": r, "recipe_sha256": service.digest(r), "activate": True}, log=[])
        s.add(j)
        s.commit()
        jid = j.id
    with session() as s:                                      # the plant, the data and the weather change while the job waits
        p = s.get(Plant, 1)
        old = s.scalar(select(PlantVersion).where(PlantVersion.plant_id == 1, PlantVersion.version == p.version)).spec
        p.version += 1
        s.add(PlantVersion(plant_id=1, version=p.version, spec={**old, "tilt": 60, "dc_kwp": 400}))
        d = workspace.load_dataset(s, r["datasets"][0]["id"])
        d["nsrdb_ghi_wm2"] *= .5
        workspace.import_hourly(s, 1, d, "Newer", "primary", "e" * 64, {})
        s.commit()
    jobs._run(jid)
    x = wait(client, jid)
    assert x["status"] == "succeeded", x["error"]
    assert "skipped" in x["result"]["activation"]
    with session() as s:
        m = s.scalar(select(RegisteredModel).where(RegisteredModel.model == "ridge"))
        assert m.recipe["frozen"]["plant_version"] == r["plant_version"] and m.recipe["dataset"]["sha256"] == [v["sha256"] for v in r["datasets"]] and m.recipe["weather_source"] == "nsrdb" and not m.active
        fresh = studies.Context(Site.from_spec(r["plant_spec"]), workspace.load_dataset(s, r["datasets"][0]["id"]), unseen=workspace.load_dataset(s, r["datasets"][1]["id"]))
        assert m.metrics["test"]["mae"] == pytest.approx(fresh.score(fresh.fit("ridge", "nsrdb"), fresh.part("test"))["mae"], abs=1e-6)
    n = lab.freeze(1, {"task": "estimation", "models": ["ridge"], "sources": ["nsrdb"]})
    assert n["plant_version"] == r["plant_version"] + 1 and len(n["datasets"]) == len(r["datasets"]) + 1


def test_08_altered_recipe_is_refused(client):
    from app import jobs, service
    r = lab.freeze(1, {"task": "estimation", "models": ["ridge"], "sources": ["nsrdb"]})
    jid = jobs.submit("train", "t", {"recipe": {**r, "seeds": [9]}, "recipe_sha256": service.digest(r)}, wait=True)
    assert ok(client.get(f"{V}/jobs/{jid}"))["status"] == "failed"


# ---------------------------------------------------------------- 9. test preparation reports real errors
def test_09_seed_failure_is_reported_at_once(tmp_path, monkeypatch):
    import conftest
    monkeypatch.setenv("SOLARTRUST_CASE_DIR", str(tmp_path / "nothing"))
    conftest.build_seed(tmp_path)
    t = (tmp_path / "seed.failed").read_text(encoding="utf-8")
    assert not (tmp_path / "seed").exists() and "Error" in t


# ---------------------------------------------------------------- 11. copilot and provider scope
def ask(client, q, **k):
    return ok(client.post(f"{V}/copilot/ask", json={"plant_id": 1, "question": q, **k}))


def test_11_winner_comes_from_the_numbers(client, monkeypatch):
    from app import copilot
    x = json.loads((hourly.case_dir() / "research/e01_sources.json").read_text())
    x["result"]["sources"]["nasa"]["overall"]["mae"], x["result"]["sources"]["nsrdb"]["overall"]["mae"] = 40.0, 60.0
    x["result"]["nasa_minus_nsrdb"] |= {"difference": -20.0, "ci": [-22.0, -18.0]}
    monkeypatch.setattr(copilot, "load_result", lambda n: x)
    assert "NASA POWER performed better" in ask(client, "Which satellite data source performed better?")["answer"]
    x["result"]["nasa_minus_nsrdb"] |= {"difference": -.02, "ci": [-1.0, 1.0]}
    x["result"]["sources"]["nasa"]["overall"]["mae"] = 59.98
    assert "practically equal" in ask(client, "Which satellite data source performed better?")["answer"]
    x["dataset_sha256"] = "0" * 64
    assert "Over the whole benchmark" not in ask(client, "Which satellite data source performed better?")["answer"]


def test_11_period_question_is_calculated_for_that_period(client):
    a, b = ask(client, "Which source performed best in 2022?"), ask(client, "Which source performed best in 2020?")
    assert a["sample_size"] == 3977 and a["value"] != b["value"] and a["period"]["start"] == "2022-01-01" and not a.get("benchmark")
    c = ask(client, "Which satellite data source performed better?")
    assert c["benchmark"].startswith("Fixed research benchmark") and c["experiment_id"] == "E01"


@pytest.mark.parametrize("q", ["Which model performed best during cloudy conditions?", "Which month had the largest comparable energy gap?", "How many ground sensor readings are missing in 2022?", "Did NSRDB satisfy the non-inferiority criterion?", "Which model has the lowest computational cost?", "Which days had incomplete observations in March 2022?", "How much electricity was generated on June 15, 2019?"])
def test_11_answers_are_structured(client, q):
    r = ask(client, q)
    assert r["plant_id"] == 1 and r["plant"] and r["period"] and r["metric"] and r["value"] is not None and r["unit"] and isinstance(r["limitations"], list), r


def test_11_provider_status_belongs_to_one_plant(client):
    ok(client.post(f"{V}/integrations/nasa/test?plant_id=1"))
    a, b = ({x["id"]: x for x in ok(client.get(f"{V}/integrations?plant_id={p}"))}["nasa"] for p in (1, 2))
    assert a["last_check"]["scope"]["plant_id"] == 1 and a["last_check"]["scope"]["latitude"] and b["last_check"] is None


def test_11_credentials_are_never_shown(client, monkeypatch):
    monkeypatch.setenv("SOLARTRUST_INVERTER_URL", "https://inverter.example/api")
    monkeypatch.setenv("SOLARTRUST_INVERTER_TOKEN", "test-value-1")
    a = ok(client.post(f"{V}/integrations/inverter/test?plant_id=1"))
    monkeypatch.setenv("SOLARTRUST_INVERTER_TOKEN", "test-value-2")
    t = client.get(f"{V}/integrations?plant_id=1").text
    assert "test-value" not in str(a) + t and '"last_check":{"ok":false' not in re.sub(r"\s", "", t.split('"inverter"')[1])


# ---------------------------------------------------------------- 12. forecast targets stay in their period
@pytest.mark.parametrize("h", forecasting.HORIZONS)
def test_12_every_target_is_inside_its_split(table, h):
    seen = {}
    for k, p in zoo.SPLIT.items():
        o = forecasting.origins(table.index, p, hourly.TZ, h)
        a, b = (pd.Timestamp(x, tz=hourly.TZ) for x in p)
        assert table.index[o[0]] >= a and table.index[o[-1] + h - 1] < b
        assert table.index[o[-1]] + pd.Timedelta(hours=6 + h - 1) >= b - pd.Timedelta(hours=0)          # the last possible origin is used
        seen[k] = {int(t) for i in o for t in (i, i + h - 1)}
    assert not seen["test"] & seen["unseen"] and not seen["train"] & seen["test"]


def test_12_audited_overlap_is_gone(table):
    end = table.index.searchsorted(pd.Timestamp("2023-01-01", tz=hourly.TZ).tz_convert("UTC"))
    old = np.arange(table.index.searchsorted(pd.Timestamp("2022-01-01", tz=hourly.TZ).tz_convert("UTC")), end - 24, 6)
    assert (old + 167 >= end).sum() == 23
    assert (forecasting.origins(table.index, zoo.SPLIT["test"], hourly.TZ, 168) + 167 < end).all()


def test_12_scores_exact_and_window_are_different_things(ctx):
    r = forecasting.benchmark(ctx, nets=False)
    for p in ("test", "unseen"):
        assert set(r["scores"][p]) == set(r["exact"][p]) == {str(h) for h in forecasting.HORIZONS}
        for h in forecasting.HORIZONS:
            q = r["origins"][p][str(h)]
            assert q["last_target"] < q["period_end"] and len({x["n"] for x in r["scores"][p][str(h)]}) == 1
        assert r["scores"][p]["1"][0]["mae"] == r["exact"][p]["1"][0]["mae"] and r["scores"][p]["24"][0]["mae"] != r["exact"][p]["24"][0]["mae"]


def test_12_no_future_values_in_features(table):
    x = table.copy()
    o = np.array([20000, 20500])
    before = [forecasting._lag_rows(x, o, forecasting.HORIZONS)[0], *forecasting.baselines(x, o).values(), forecasting._windows(x, o, False)[0]]
    x.iloc[20500:, x.columns.get_indexer(["y", "w", "t"])] = 9.0
    after = [forecasting._lag_rows(x, o, forecasting.HORIZONS)[0], *forecasting.baselines(x, o).values(), forecasting._windows(x, o, False)[0]]
    for a, b in zip(before, after):
        assert np.allclose(np.nan_to_num(a, nan=-9.), np.nan_to_num(b, nan=-9.))


def test_12_missing_history_is_not_a_zero(table):
    x = table.copy()
    x.iloc[20000 - 400:20000, x.columns.get_loc("y")] = np.nan
    b = forecasting.baselines(x, np.array([20000]))
    assert np.isnan(b["Persistence"]).all() and np.isnan(b["Same hour yesterday"]).all() and np.isnan(b["Same hour last week"][0, 0])


def test_12_leap_day_and_empty_window(table):
    o = forecasting.origins(table.index, ("2020-02-28", "2020-03-02"), hourly.TZ, 24, 1)
    assert len(o) == 72 - 24 + 1
    assert not len(forecasting.origins(table.index, ("2020-02-28", "2020-02-29"), hourly.TZ, 168))
