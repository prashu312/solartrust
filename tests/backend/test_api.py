import io

import httpx
import pandas as pd
import pytest
from app import providers
from conftest import SAMPLES
from pypdf import PdfReader

V = "/api/v1"
PLANT = {"name": "Test roof", "latitude": 12.97, "longitude": 77.59, "timezone": "Asia/Kolkata", "dc_kwp": 100, "ac_limit_kw": 80, "tilt": 13, "azimuth": 180,
         "tariff": 3, "currency": "INR"}


def plants(c):
    return c.get(f"{V}/plants").json()


def base(c, i=0, j=0):
    return plants(c)[i]["runs"][j]["id"]


def drop30(rid, **k):
    return {"run_id": rid, "name": "30% drop", "changes": [{"kind": "reduction", "percent": 30, "start": "2022-09-13T10:00:00-07:00", "end": "2022-09-13T16:00:00-07:00", **k}]}


def test_health_and_openapi(client):
    h = client.get(f"{V}/health").json()
    assert h["migration"] == "0003" and h["baseline_runs"] == 3 and h["external_calls"] == "disabled"
    assert "/api/v1/runs/{run_id}/report.pdf" in client.get(f"{V}/openapi.json").json()["paths"]


def test_seed_is_idempotent(client):
    from app import seed
    before = (len(plants(client)), len(client.get(f"{V}/runs").json()))
    assert seed.seed() == []
    assert before == (len(plants(client)), len(client.get(f"{V}/runs").json()))


def test_default_window_is_quiet_and_real_outage_is_found(client):
    a = client.get(f"{V}/runs/{base(client)}").json()
    assert a["mode"] == "replay" and not a["simulated"] and a["result"]["events"] == [] and a["result"]["quality"]["coverage_pct"] == 100
    b = client.get(f"{V}/runs/{base(client, 0, 1)}").json()["result"]["events"][0]
    assert b["flag"] == "zero_output" and b["start"].startswith("2022-02-18T21") and b["end"].startswith("2022-03-07T19")


def test_duplicate_submission_returns_same_run(client, finish):
    b = {"plant_id": 1, "start": "2022-06-01", "end": "2022-06-07"}
    x, y = client.post(f"{V}/runs", json=b).json(), client.post(f"{V}/runs", json=b).json()
    assert x["run_id"] == y["run_id"] and y["deduplicated"]
    finish(client, x["run_id"])


def test_window_inside_training_has_no_ml(client, finish):
    r = finish(client, client.post(f"{V}/runs", json={"plant_id": 1, "start": "2020-06-01", "end": "2020-06-07"}).json()["run_id"])
    assert list(r["result"]["models"]) == ["physics"] and "independent test" in r["result"]["ml_suppressed_reason"]


def test_no_overlap_is_explained(client):
    r = client.post(f"{V}/runs", json={"plant_id": 1, "start": "2024-06-01", "end": "2024-06-07"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_overlap" and "meter" in r.json()["error"]["details"]


def test_scenario_is_isolated_then_reset(client, finish):
    rid = base(client)
    before = client.get(f"{V}/runs/{rid}").json()["result"]
    ts = client.get(f"{V}/runs/{rid}/timeseries").json()
    r = finish(client, client.post(f"{V}/scenarios", json=drop30(rid)).json()["run_id"])
    assert r["simulated"] and r["mode"] == "scenario" and r["model_id"] == client.get(f"{V}/runs/{rid}").json()["model_id"]
    e = r["result"]["events"]
    assert len(e) == 1 and e[0]["start"] == "2022-09-13T17:00:00+00:00"
    ch = r["result"]["scenario_changes"][0]
    assert ch["energy_after_kwh"] == pytest.approx(.7 * ch["energy_before_kwh"]) and ch["rows_changed"] == 24
    lost = before["models"]["ml"]["measured_kwh"] - r["result"]["models"]["ml"]["measured_kwh"]
    assert lost == pytest.approx(ch["energy_before_kwh"] - ch["energy_after_kwh"], abs=.1)
    assert client.get(f"{V}/runs/{rid}").json()["result"] == before and client.get(f"{V}/runs/{rid}/timeseries").json() == ts
    out = client.post(f"{V}/demo/reset").json()
    assert out["runs_deleted"] == 1 and client.get(f"{V}/runs/{r['id']}").status_code == 404
    assert client.get(f"{V}/runs/{rid}").json()["result"] == before
    assert client.post(f"{V}/demo/reset").json()["runs_deleted"] == 0


def test_outage_and_missing_scenarios_differ(client, finish):
    rid = base(client)
    w = {"start": "2022-09-13T10:00:00-07:00", "end": "2022-09-13T16:00:00-07:00"}
    go = lambda k: finish(client, client.post(f"{V}/scenarios", json={"run_id": rid, "name": k, "changes": [{"kind": k, **w}]}).json()["run_id"])["result"]  # noqa: E731
    o, m = go("outage"), go("missing")
    assert o["events"][0]["flag"] == "zero_output" and o["quality"]["coverage_pct"] == 100 and not o["sensor_gaps"]
    assert m["events"] == [] and m["sensor_gaps"][0]["intervals"] == 12 and m["quality"]["coverage_pct"] < 100


def test_bad_scenarios(client):
    rid = base(client)
    assert client.post(f"{V}/scenarios", json=drop30(rid, start="2022-08-01T10:00:00-07:00")).status_code == 422
    assert client.post(f"{V}/scenarios", json=drop30(rid, percent=None)).status_code == 422


def test_tariff_reprices_without_touching_the_original(client):
    rid = base(client, 0, 1)
    a = client.get(f"{V}/runs/{rid}").json()
    n = client.post(f"{V}/runs/{rid}/tariff", json={"tariff": 0.2}).json()["run_id"]
    b = client.get(f"{V}/runs/{n}").json()
    assert n != rid and b["model_id"] == a["model_id"]
    assert b["result"]["models"]["ml"]["revenue_exposure"] == pytest.approx(2 * a["result"]["models"]["ml"]["revenue_exposure"])
    assert client.get(f"{V}/runs/{rid}").json()["financial"]["tariff"] == 0.1
    assert client.post(f"{V}/runs/{n}/tariff", json={"tariff": 0.1}).json()["run_id"] == rid


def test_plant_edits_do_not_rewrite_history(client):
    p = client.post(f"{V}/plants", json=PLANT).json()
    assert client.put(f"{V}/plants/{p['id']}", json={**PLANT, "tilt": 20}).json()["version"] == 2
    old = client.get(f"{V}/runs/{base(client)}").json()
    body = {k: v for k, v in plants(client)[0].items() if k in {*PLANT, "mounting", "losses"}}
    assert client.put(f"{V}/plants/1", json={**body, "tilt": 10}).json()["version"] == 2
    assert client.get(f"{V}/runs/{base(client)}").json()["plant"]["tilt"] == old["plant"]["tilt"] == 25


@pytest.mark.parametrize("bad", [{"latitude": 95}, {"azimuth": 360}, {"timezone": "Mars/Base"}, {"dc_kwp": 5000}, {"grid_factor": .7}, {"extra": 1}, {"losses": {"soiling": 99}}])
def test_plant_validation(client, bad):
    r = client.post(f"{V}/plants", json={**PLANT, **bad})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input" and r.json()["error"]["message"]


def upload(c, pid, name, path="imports", **d):
    return c.post(f"{V}/plants/{pid}/{path}", files={"file": (name, (SAMPLES / name).read_bytes())}, data=d)


def test_import_flow_and_mismatched_dates(client, monkeypatch, finish):
    pid = client.post(f"{V}/plants", json=PLANT).json()["id"]
    f = client.get(f"{V}/plants/{pid}/feeds").json()
    assert f["inverter"]["label"] == "Not connected" and "No meter readings" in f["reason"]
    assert upload(client, pid, "invalid_mixed_units.csv", "imports/validate").json()["error"]["code"] == "mixed_units"
    v = upload(client, pid, "invalid_rows.csv", "imports/validate").json()
    assert (v["accepted"], v["rejected"], v["implausible"]) == (6, 6, 1)
    a, b = upload(client, pid, "valid_power.csv").json(), upload(client, pid, "valid_power.csv").json()
    assert a["created"] and not b["created"] and a["feed"]["id"] == b["feed"]["id"]
    # Weather for other dates: shown separately, never compared
    live(monkeypatch, pd.date_range("2026-06-01T01:00Z", periods=48, freq="h"))
    assert client.post(f"{V}/plants/{pid}/weather/refresh").json()["outcome"] == "refreshed"
    f = client.get(f"{V}/plants/{pid}/feeds").json()
    assert f["overlap"] is None and "different dates" in f["reason"] and f["meter"] and f["weather"]
    # Matching dates: a connected run works, physics only
    live(monkeypatch, pd.date_range("2024-01-14T19:00Z", periods=72, freq="h"))
    client.post(f"{V}/plants/{pid}/weather/refresh")
    r = finish(client, client.post(f"{V}/runs", json={"plant_id": pid, "start": "2024-01-15", "end": "2024-01-17", "mode": "connected"}).json()["run_id"])
    assert r["result"]["interval_minutes"] == 60 and r["result"]["primary_model"] == "physics" and "180" in r["result"]["ml_suppressed_reason"]
    client.post(f"{V}/demo/reset")
    assert client.get(f"{V}/runs/{r['id']}").status_code == 200, "reset must not touch the user's own plants"


def live(monkeypatch, times, status=200):
    import numpy as np
    t = [x.strftime("%Y-%m-%dT%H:%M") for x in times]
    sun = np.clip(np.sin((times.hour + 5 - 6) % 24 / 12 * np.pi), 0, None) * 800
    sun = np.where((times.hour + 5 - 6) % 24 < 12, sun, 0).tolist()

    def h(req):
        if status != 200:
            return httpx.Response(status)
        if "satellite" in req.url.host:
            return httpx.Response(200, json={"latitude": 13, "longitude": 77.6, "hourly": {"time": t, "shortwave_radiation": sun, "direct_normal_irradiance": sun, "diffuse_radiation": [x * .2 for x in sun]}})
        return httpx.Response(200, json={"hourly": {"time": t, "temperature_2m": [25] * len(t), "wind_speed_10m": [2] * len(t)}})
    monkeypatch.delenv("SOLARTRUST_OFFLINE", raising=False)
    monkeypatch.setattr(providers, "make_client", lambda: httpx.Client(transport=httpx.MockTransport(h)))
    monkeypatch.setattr(providers, "BACKOFF", 0)


@pytest.mark.parametrize("status,code", [(429, "quota"), (503, "provider_error"), (400, "bad_request")])
def test_provider_failure_keeps_last_snapshot(client, monkeypatch, status, code):
    pid = client.post(f"{V}/plants", json=PLANT).json()["id"]
    live(monkeypatch, pd.date_range("2026-06-01T01:00Z", periods=48, freq="h"), status)
    r = client.post(f"{V}/plants/{pid}/weather/refresh").json()
    assert r["outcome"] == "no_cache" and r["feed"] is None and r["error"]["code"] == code
    live(monkeypatch, pd.date_range("2026-06-01T01:00Z", periods=48, freq="h"))
    good = client.post(f"{V}/plants/{pid}/weather/refresh").json()["feed"]
    live(monkeypatch, pd.date_range("2026-06-01T01:00Z", periods=48, freq="h"), status)
    r = client.post(f"{V}/plants/{pid}/weather/refresh").json()
    assert r["outcome"] == "using_cache" and r["stale"] and r["feed"]["id"] == good["id"]


def test_offline_switch_and_allowlist(client):
    pid = client.post(f"{V}/plants", json=PLANT).json()["id"]
    assert client.post(f"{V}/plants/{pid}/weather/refresh").json()["error"]["code"] == "offline"
    assert client.post(f"{V}/live-weather-check?plant_id=1").json()["outcome"] == "no_cache"
    with pytest.raises(providers.ProviderError, match="allowlist"):
        providers.get_json("https://example.com/x")
    assert client.post(f"{V}/plants/{pid}/inverter/refresh").json()["error"]["code"] == "not_connected"


def test_timeout_is_retried(monkeypatch):
    n = []

    def h(req):
        n.append(1)
        raise httpx.ConnectTimeout("slow")
    monkeypatch.delenv("SOLARTRUST_OFFLINE", raising=False)
    with pytest.raises(providers.ProviderError) as e:
        providers.get_json(providers.SATELLITE, client=httpx.Client(transport=httpx.MockTransport(h)), sleep=lambda _: None)
    assert e.value.code == "timeout" and len(n) == providers.RETRIES


def test_inverter_contract(monkeypatch):
    monkeypatch.delenv("SOLARTRUST_OFFLINE", raising=False)
    monkeypatch.setenv("SOLARTRUST_INVERTER_URL", "https://inv.college.test/readings")
    monkeypatch.setenv("SOLARTRUST_INVERTER_TOKEN", "t0ken")
    seen = {}

    def h(req):
        seen.update(auth=req.headers["authorization"], method=req.method)
        return httpx.Response(200, json=[{"timestamp": "2024-01-15T10:00:00+05:30", "interval_minutes": 15, "ac_power_kw": 40}])
    raw = providers.fetch_inverter(lambda: httpx.Client(transport=httpx.MockTransport(h)))
    assert seen == {"auth": "Bearer t0ken", "method": "GET"} and b"40" in raw


def test_exports_match_dashboard(client, finish):
    rid = finish(client, client.post(f"{V}/scenarios", json=drop30(base(client))).json()["run_id"])["id"]
    r = client.get(f"{V}/runs/{rid}").json()["result"]
    d = pd.read_csv(io.BytesIO(client.get(f"{V}/runs/{rid}/intervals.csv").content), encoding="utf-8-sig")
    inc = d[d.included_in_totals]
    for k in ("physics", "ml"):
        assert inc[f"{k}_kwh"].sum() == pytest.approx(r["models"][k]["expected_kwh"], abs=.5)
    assert inc.measured_kwh.sum() == pytest.approx(r["models"]["ml"]["measured_kwh"], abs=.5)
    assert set(d.data_label) == {"SIMULATED"} and set(d.event.dropna()) == {1}
    res = client.get(f"{V}/runs/{rid}/report.pdf")
    assert "SIMULATED" in res.headers["content-disposition"]
    pages = [p.extract_text() for p in PdfReader(io.BytesIO(res.content)).pages]
    assert all("SIMULATED DATA" in p for p in pages) and len(pages) >= 2
    text = " ".join(pages)
    for k in ("physics", "ml"):
        assert f"{r['models'][k]['expected_kwh']:,.1f} kWh" in text and f"{r['models'][k]['signed_gap_kwh']:+,.1f} kWh" in text
    assert rid in text


def test_rupee_and_no_watermark_on_real(client):
    text = lambda rid: " ".join(p.extract_text() for p in PdfReader(io.BytesIO(client.get(f"{V}/runs/{rid}/report.pdf").content)).pages)  # noqa: E731
    assert "₹" in text(base(client, 1)) and "CO₂" not in text(base(client, 1)) and "SIMULATED DATA" in text(base(client, 1))
    assert "SIMULATED" not in text(base(client))


@pytest.mark.parametrize("q,intent,has", [("Why was this day flagged?", "why_flagged", "Next check"), ("How much revenue is at risk?", "exposure", "$"),
                                          ("Which readings were excluded?", "exclusions", "daylight intervals"), ("how do the models compare", "models", "Physics estimate"),
                                          ("Was sunlight also low?", "weather", "kWh/m²"), ("tell me a joke", "unknown", "only answer")])
def test_assistant(client, q, intent, has):
    rid = base(client, 0, 1)
    a = client.post(f"{V}/runs/{rid}/questions", json={"question": q}).json()
    assert a["intent"] == intent and has in a["answer"]
    assert all(c["run_id"] == rid for c in a["citations"]) and (a["citations"] or intent == "unknown")


def test_interval_trace_reproduces_the_result(client):
    d = client.get(f"{V}/runs/{base(client)}/interval", params={"at": "2022-09-13T12:00:00-07:00"}).json()
    v = d["values"]
    assert len(d["source_meter"]) == 2 and sum(x["kw"] for x in d["source_meter"]) / 2 == pytest.approx(v["measured_kw"], abs=.01)
    dc = v["poa_effective"] / 1000 * d["dc_kwp"] * (1 + d["gamma_pdc"] * (v["cell_temp"] - 25))
    assert dc * (1 - d["total_loss_pct"] / 100) == pytest.approx(v["dc_kw"], rel=1e-3)


def test_failed_run_can_be_retried(client, finish, monkeypatch):
    from app import service
    real = service._execute
    monkeypatch.setattr(service, "_execute", lambda *_: 1 / 0)
    rid = client.post(f"{V}/runs", json={"plant_id": 2, "start": "2024-01-09", "end": "2024-01-10"}).json()["run_id"]
    assert "division" not in finish(client, rid, "failed")["error"]["message"]
    monkeypatch.setattr(service, "_execute", real)
    assert client.post(f"{V}/runs/{rid}/retry").status_code == 202
    finish(client, rid)
    assert client.post(f"{V}/runs/{rid}/retry").status_code == 409


def test_interrupted_run_is_marked_failed(client):
    from app import service
    from app.db import Run, session
    with session() as s:
        s.get(Run, base(client)).status = "running"
        s.commit()
    service.recover_interrupted()
    with session() as s:
        assert [r.error["code"] for r in s.query(Run).filter(Run.status == "failed")] == ["interrupted"]


def test_cross_origin_and_foreign_host_refused(client):
    assert client.post(f"{V}/demo/reset", headers={"origin": "https://evil.example"}).status_code == 403
    assert client.get(f"{V}/health", headers={"host": "evil.example"}).status_code == 400
