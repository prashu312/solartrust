"""New methods: explanations, detectors, drift monitors, multi-plant tools, statistics and the experiment pages."""
import json

import numpy as np
import pandas as pd
import pytest
from app import adapter, detectors, evalstats, hourly, multisite, provenance, studies, tables, zoo
from app.pipelines import Site

V = "/api/v1"
torch = pytest.mark.skipif(not zoo.available("mlp"), reason="needs the research profile")


@pytest.fixture(scope="module")
def ctx():
    return studies.Context(Site(latitude=38.996306, longitude=-122.134111, dc_kwp=892.8, ac_limit_kw=706, tilt=25, azimuth=180), hourly.load_complete(), hourly.TZ, hourly.load_holdout())


@pytest.mark.parametrize("n", list(zoo.NAMES))
def test_every_model_explains_its_own_prediction(ctx, n):
    if not zoo.available(n):
        pytest.skip("needs the research profile")
    p = {"n_estimators": 20} if n in ("forest", "extra_trees", "hybrid_forest") else None
    m = ctx.fit(n, "nsrdb", params=p)
    d = ctx.part("test").iloc[1500:1503]
    a = adapter.ModelAdapter(m, ctx.site, ctx.part("train", True).iloc[::100])
    cols, v, base = a.explain(d, permutations=6)
    total = v.sum(1) + base + (d.physics_nsrdb.to_numpy() if n.startswith("hybrid_") else 0)
    assert np.allclose(total, m.raw(d), atol=.5) and v.shape == (3, len(cols))
    c = a.capabilities()
    assert c["method"] and isinstance(c["exact"], bool) and a.metadata()["source"] == "nsrdb"
    q = m.predict(ctx.part("test"))
    assert q.min() >= 0 and q.max() <= 706


def test_source_neutral_cleaning_uses_no_weather(ctx):
    a = zoo.downtime(ctx.f, ctx.tz, ctx.limit)
    f = ctx.f.copy()
    for c in [c for c in f if any(s in c for s in ("nasa", "nsrdb", "ground", "physics", "poa", "ghi"))]:
        f[c] = np.nan if f[c].dtype.kind == "f" else f[c]
    assert (zoo.downtime(f, ctx.tz, ctx.limit) == a).all() and a.sum() > 100
    assert not zoo.downtime(ctx.f, ctx.tz, ctx.limit, "none").any()
    with pytest.raises(ValueError):
        zoo.downtime(ctx.f, ctx.tz, ctx.limit, "other")


def test_non_inferiority_convention():
    b = {"ci": [5.0, 14.2], "upper_one_sided_95": 13.5}
    r = evalstats.non_inferiority(b, 14.12)
    assert not r["non_inferior"] and r["non_inferior_one_sided_95"]


def test_hac_and_effect_size():
    rng = np.random.default_rng(0)
    day = np.repeat(pd.date_range("2022-01-01", periods=150).strftime("%Y-%m-%d"), 5)
    a = rng.integers(0, 1024, 750) / 1024                     # exact binary fractions, so a constant difference has exactly zero spread
    assert evalstats.hac_test(a + .25, a + rng.normal(0, .1, 750), day)["p_value"] < .001 and evalstats.effect_size(a + .25, a, day) is None
    with pytest.raises(evalstats.InsufficientData):
        evalstats.hac_test(a[:20], a[:20], day[:20])


def test_monitors_find_a_change_and_stay_quiet_without_one():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 1, 300)
    y = np.r_[x[:200], x[200:] + 3]
    assert not detectors.cusum(x, 0, 1, .5, 8) and 200 <= detectors.cusum(y, 0, 1, .5, 8)[0] <= 210
    assert detectors.change_points(x) == [] and abs(detectors.change_points(y)[0] - 200) <= 3
    assert 200 <= detectors.page_hinkley(y, .05, 20)[0] < 230
    assert detectors.psi(x, rng.normal(0, 1, 5000)) < .1 < .25 < detectors.psi(x, x + 2)


def test_sensor_or_plant():
    k = lambda m, s: detectors.classify_day(m, s, .8, (.9, 1.1))  # noqa: E731
    assert [k(1, 1), k(.5, 1), k(1, .5), k(.5, .5)] == ["normal", "generation", "sensor", "both"]


@torch
def test_self_supervised_masks_only_real_values():
    from app.seqnets import Regressor, pretrain
    rng = np.random.default_rng(0)
    z = rng.normal(size=(600, 2))
    x = np.c_[z, z @ [[1, 1], [1, -1]]]
    x[::10, 0] = np.nan
    enc, sc, info = pretrain(x, x[:200], 1, epochs=5)
    assert info["rows"] == 540 and info["rows_removed_for_real_gaps"] == 60 and np.isfinite(info["masked_error"])
    ok = np.isfinite(x).all(1)
    m = Regressor(1, enc, sc, epochs=10).fit(x[ok], z[ok, 0] * .1, x[ok][:50], z[ok, 0][:50] * .1)
    assert np.array_equal(m.predict(x[ok][:5]), m.predict(x[ok][:5])) and m.predict(x[ok][:5], 4).shape == (4, 5)


@torch
@pytest.mark.parametrize("kind", ["lstm", "gru", "tcn", "transformer", "tft"])
def test_sequence_networks_learn_and_repeat(kind):
    from app import nets
    rng = np.random.default_rng(0)
    P, F = rng.random((80, 48, 5)).astype(np.float32), rng.random((80, 30, 3)).astype(np.float32)
    Y = F[..., 0] * P[:, -1:, 0]
    M = np.ones_like(Y)
    m, h = nets.train_sequence(kind, P, F, Y, M, P[:20], F[:20], Y[:20], M[:20], epochs=3, seed=3)
    a = nets.sequence_predict(m, P[:4], F[:4])
    b = nets.sequence_predict(nets.train_sequence(kind, P, F, Y, M, P[:20], F[:20], Y[:20], M[:20], epochs=3, seed=3)[0], P[:4], F[:4])
    assert a.shape == (4, 30) and np.allclose(a, b, atol=1e-5) and len(h) == 3
    if kind == "tft":
        q = nets.sequence_predict(m, P[:4], F[:4], quantiles=True)
        assert (np.diff(q, axis=-1) >= -1e-6).all()
        G = F.copy()
        G[:, 20:] = 9
        assert np.allclose(nets.sequence_predict(m, P[:4], G[:4])[:, :20], a[:, :20], atol=1e-5)      # later inputs never reach earlier hours


def test_second_plant_and_other_plant_model(ctx):
    d, meta = multisite.load_9068()
    assert meta["clock_check"]["chosen"].startswith("America/Denver") and len(d) == meta["hours"] and d.meter_kw.max() <= meta["ac_capacity_kw"]
    S = multisite.sites(ctx)
    assert set(S) == {"2107", "9068"}
    for s in S.values():
        x = multisite.part(s, "validation")
        run = x[~x.down]                                       # physics cannot know about shutdowns
        lag = {h: run.y.corr(x.physics.shift(h, freq="h").reindex(run.index)) for h in (-1, 0, 1)}
        assert x.y.max() <= 1.02 and x.physics.between(0, 1).all() and lag[0] > .85 and max(lag, key=lag.get) == 0


def test_before_and_after(ctx):
    x = pd.Series(np.random.default_rng(0).normal(1, .02, 200), pd.date_range("2022-01-01", periods=200))
    y = x.copy()
    y.iloc[100:] += .05
    r = multisite.interrupted_series(y, "2022-04-11", 60)
    assert r["ci"][0] > .02 and abs(r["level_change"] - .05) < .02
    assert multisite.difference_in_differences(y, x, "2022-04-11")["ci"][0] > .02
    with pytest.raises(evalstats.InsufficientData):
        multisite.interrupted_series(y, "2022-01-05", 60)


def test_lifetime_on_known_distribution():
    rng = np.random.default_rng(3)
    life = 12 * rng.weibull(2.5, 400)
    end = np.minimum(life, 10)
    f = pd.DataFrame({"equipment_id": range(400), "start": "2010-01-01", "end": pd.Timestamp("2010-01-01") + pd.to_timedelta((end * 365.25).round().clip(1), unit="D"), "failed": (life <= 10).astype(int), "load": rng.normal(size=400)})
    r = multisite.survival(f)
    assert r["weibull"]["shape"] == pytest.approx(2.5, rel=.15) and r["weibull"]["scale_years"] == pytest.approx(12, rel=.1) and r["still_working"] > 0 and "load" in r["cox"]
    assert r["kaplan_meier"][0]["survival"] > r["kaplan_meier"][-1]["survival"]
    with pytest.raises(evalstats.InsufficientData):
        multisite.survival(f.assign(failed=0))
    with pytest.raises(ValueError):
        multisite.survival(f.drop(columns="failed"))


def test_stored_results_are_complete_and_readable():
    d = hourly.case_dir() / "research"
    for n in tables.ALL:
        x = json.loads((d / f"{n}.json").read_text(encoding="utf-8"))
        s = provenance.assess(x)
        assert s["status"] not in ("FAILED", "INVALID_CHECKSUM", "STALE_DATA", "INCOMPLETE", "HISTORICAL"), (n, s)
        t = tables.tables(n, x["result"])
        assert t and all(len(r) == len(q["head"]) for q in t for r in q["rows"]), n
        assert "nan" not in json.dumps(t).lower().split('"'), n
    assert {n for g in tables.GROUPS.values() for n in g} == set(tables.ALL)


def test_displayed_stored_and_answered_numbers_agree(client):
    x = json.loads((hourly.case_dir() / "research/e05_substitution.json").read_text(encoding="utf-8"))["result"]["results"]["nsrdb"]["unseen"]["extra_error"]
    page = client.get(f"{V}/research/experiments/e05_substitution").json()["tables"][0]
    row = next(r for r in page["rows"] if r[0] == "NSRDB" and r[1] == "2023")
    want = f"{x['difference']:+.1f} ({x['ci'][0]:+.1f} to {x['ci'][1]:+.1f})"
    assert row[4] == want and want in client.get(f"{V}/research/results/e05_substitution.csv").content.decode("utf-8-sig")
    a = client.post(f"{V}/copilot/ask", json={"plant_id": 1, "question": "Did NSRDB satisfy the non-inferiority criterion?"}).json()
    assert a["value"] == pytest.approx(x["difference"]) and f"{x['difference']:.1f} kW" in a["answer"] and a["confidence_interval"] == pytest.approx(x["ci"])


def test_experiment_and_record_routes(client):
    ix = client.get(f"{V}/research/experiments").json()
    assert len(ix) == len(tables.ALL) and all(e["status"] for e in ix)
    assert client.get(f"{V}/research/experiments/nothing").status_code == 404
    r = client.get(f"{V}/research/maintenance-effect?plant_id=1&event=2021-05-10").json()
    assert r["status"] == "ok" and len(r["ci"]) == 2 and r["limitations"]
    assert client.get(f"{V}/research/maintenance-effect?plant_id=1&event=2010-05-10").json()["status"] == "insufficient_data"
    assert client.post(f"{V}/research/lifetime", json={"records": "a,b\n1,2"}).status_code == 422
    assert client.post(f"{V}/research/lifetime", json={"records": "equipment_id,start,end,failed\n1,2010-01-01,2012-01-01,1"}).json()["status"] == "insufficient_data"
    assert client.get(f"{V}/forecasting/realized?plant_id=1").json()["status"] == "BLOCKED_BY_DATA"


def test_prepared_models_follow_protocol_2_and_old_ones_stay(client):
    from app import seed
    from app.db import RegisteredModel, session
    from sqlalchemy.orm.attributes import flag_modified
    with session() as s:
        for m in s.query(RegisteredModel):
            m.recipe = {k: v for k, v in m.recipe.items() if k != "exclusion"}
            flag_modified(m, "recipe")
        s.commit()
        n = s.query(RegisteredModel).count()
    log = seed.seed()
    assert any("protocol 2" in x for x in log) and any("incidents" in x for x in log)
    ms = client.get(f"{V}/models?plant_id=1").json()
    assert len(ms) == n + 3 and all(m["version"] == 2 for m in ms if m["active"]) and seed.seed() == []
    old = next(m for m in ms if m["version"] == 1)
    client.post(f"{V}/models/{old['id']}/activate")
    assert seed.seed() == []                                    # a chosen rollback is respected
