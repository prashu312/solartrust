import base64
import io
import time

import numpy as np
import pandas as pd
import pytest

V = "/api/v1"


def wait(c, eid, status="succeeded"):
    for _ in range(600):
        e = c.get(f"{V}/experiments/{eid}").json()
        if e["status"] in ("succeeded", "failed"):
            assert e["status"] == status, e["error"]
            return e
        time.sleep(0.1)
    raise AssertionError("experiment did not finish")


def start(c, **b):
    r = c.post(f"{V}/experiments", json={"plant_id": 1, "name": "test", **b})
    assert r.status_code == 202, r.text
    return r.json()


def test_history_matches_run_and_shows_outage(client):
    h = client.get(f"{V}/plants/1/history").json()
    assert len(h["days"]) in (1460, 1461) and set(h["role"]) == {"train", "validation", "calibration", "test"}
    d = pd.DataFrame(h["daily"], index=h["days"])
    run = client.get(f"{V}/runs/{client.get(f'{V}/plants').json()[0]['runs'][0]['id']}").json()["result"]["models"]
    w = d["2022-09-08":"2022-09-21"]
    assert w.measured_kwh.sum() == pytest.approx(run["ml"]["measured_kwh"], abs=1) and w.ml_kwh.sum() == pytest.approx(run["ml"]["expected_kwh"], abs=1)
    g = np.frombuffer(base64.b64decode(h["grid"]["measured"]), np.uint8).reshape(len(h["days"]), h["slots"])
    a, b = h["days"].index("2022-02-19"), h["days"].index("2022-03-06")
    assert g[a:b + 1].max() == 0 and g[a - 5].max() > 200


def test_short_history_explains_itself(client):
    assert client.get(f"{V}/plants/2/history").json()["split"] is None
    r = client.post(f"{V}/experiments", json={"plant_id": 2, "kind": "rules", "name": "x1"})
    assert r.status_code == 409 and "360 days" in r.json()["error"]["message"]


def test_rule_experiment_agrees_with_published_evaluation(client):
    p = {"period": "confirm", "rules": ["ml_band", "physics_band", "fixed_pct"], "min_runs": [3, 6], "losses": [30, 100], "days": 80}
    a = start(client, kind="rules", rules=p)
    b = start(client, kind="rules", rules={**p, "min_runs": [6, 3]})
    assert a["experiment_id"] == b["experiment_id"] and b["deduplicated"]
    e = wait(client, a["experiment_id"])
    r = pd.DataFrame(e["result"]["rows"]).set_index(["rule", "min_run", "loss_pct"])
    ev = client.get(f"{V}/runs/{client.get(f'{V}/plants').json()[0]['runs'][0]['id']}/model").json()["evaluation"]
    for rule in p["rules"]:
        assert r.loc[(rule, 3, 30), "alert_days_per_100"] == pytest.approx(ev["observed_alert_frequency_outside_labels"][rule]["alert_days_per_100"], abs=.4)
        assert r.loc[(rule, 3, 30), "detected_pct"] == pytest.approx(ev["injection"]["cases"]["reduction_30pct"][rule]["flagged_pct"], abs=1.3)
        assert r.loc[(rule, 6, 30), "alert_days_per_100"] <= r.loc[(rule, 3, 30), "alert_days_per_100"]
    assert e["confirm_looks"] == 1 and e["inputs"]["split"]["cal_end"] == "2022-01-01"
    csv = pd.read_csv(io.BytesIO(client.get(f"{V}/experiments/{e['id']}/results.csv").content), encoding="utf-8-sig")
    assert len(csv) == len(e["result"]["rows"]) and "detected_ci_low" in csv
    client.post(f"{V}/demo/reset")
    assert client.get(f"{V}/experiments/{e['id']}").status_code == 200
    assert client.delete(f"{V}/experiments/{e['id']}").status_code == 200 and client.get(f"{V}/experiments/{e['id']}").status_code == 404


def test_model_experiment(client):
    e = wait(client, start(client, kind="models", models={"period": "confirm", "algorithms": ["boosted trees", "linear"], "remove_groups": ["irradiance"], "training_months": [6]})["experiment_id"])
    r = pd.DataFrame(e["result"]["rows"])
    assert r.model.tolist() == ["physics only", "boosted trees", "linear", "boosted trees", "boosted trees"]
    assert r.mae_kw[0] == pytest.approx(53.95, abs=.02) and r.mae_kw[1] == pytest.approx(48.03, abs=.05)
    assert r.gain_ci[1][0] <= r.gain_vs_physics_kw[1] <= r.gain_ci[1][1] and r.gain_vs_physics_kw[0] == 0


@pytest.mark.parametrize("bad", [{"min_runs": []}, {"losses": [0]}, {"from_hour": 16, "to_hour": 10}, {"level": 1.5}, {"extra": 1}])
def test_experiment_validation(client, bad):
    assert client.post(f"{V}/experiments", json={"plant_id": 1, "kind": "rules", "name": "bad", "rules": bad}).status_code == 422


def test_event_labels(client):
    log = client.get(f"{V}/plants/1/event-log").json()
    assert log["labelled"] == 1 and log["false_alarm_share_pct"] == 0
    built = [e for e in log["events"] if e["source"] == "inverter evidence"]
    assert len(built) == 1 and built[0]["flag"] == "zero_output"
    e = next(x for x in log["events"] if x["label"] is None)
    k = {"start": e["start"], "end": e["end"]}
    r = client.put(f"{V}/plants/1/event-log", json={**k, "label": "weather_or_shade", "note": "=smoke"}).json()
    assert (r["labelled"], r["false_alarms"], r["false_alarm_share_pct"]) == (2, 1, 50)
    assert client.put(f"{V}/plants/1/event-log", json={**k, "label": None}).json()["labelled"] == 1
    assert client.put(f"{V}/plants/1/event-log", json={"start": "x", "end": "y", "label": "normal"}).status_code == 404


def test_dataset_export(client):
    d = pd.read_csv(io.BytesIO(client.get(f"{V}/plants/1/dataset.csv").content))
    assert [x["column"] for x in client.get(f"{V}/data-dictionary").json()] == list(d.columns)
    assert len(d) > 70000 and set(d.role) == {"train", "validation", "calibration", "test"}
    t = d[(d.role == "test") & d.measured_kw.notna() & (d.elevation > 0)]
    assert (t.physics_kw - t.measured_kw).abs().mean() == pytest.approx(67.7, abs=.1)
