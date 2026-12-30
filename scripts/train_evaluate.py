"""Train on the pinned real case and write docs/model_evaluation.json (offline, deterministic)."""
import dataclasses
import json
import sys
from pathlib import Path

import sklearn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import ml, realcase
from app.evaluate import run_all

labels = json.loads((ROOT / "data/real/inverter_crosscheck.json").read_text())["labels"]
meter = realcase.load_meter()
weather, _ = realcase.load_weather()
fitted, res, frame = run_all(meter.readings, weather, realcase.SPEC, realcase.SPLIT, realcase.TZ, labels)
res.update({"split": realcase.SPLIT, "seed": ml.SEED, "features": ml.FEATURES, "sklearn": sklearn.__version__, "exclusions": fitted["exclusions"],
            "window_error": {"physics": fitted["window_physics"], "ml": fitted["window_ml"]}})
if "--sensitivity" in sys.argv:
    res["sensitivity"] = {}
    for name, kw in (("ac_limit_662.4_kw", {"ac_limit_kw": 662.4}), ("tilt_20_deg", {"tilt": 20}), ("azimuth_190_deg", {"azimuth": 190})):
        _, r, _ = run_all(meter.readings, weather, dataclasses.replace(realcase.SPEC, **kw), realcase.SPLIT, realcase.TZ, labels)
        res["sensitivity"][name] = {m: r["excluding_labelled_outage"][m] for m in ("physics", "ml")}
if "--no-write" not in sys.argv:
    (ROOT / "docs/model_evaluation.json").write_text(json.dumps(res, indent=1, default=str))
if "--pickle" in sys.argv:
    frame.to_pickle(ROOT / ".cache/test_frame.pkl")
print(json.dumps({k: res[k] for k in ("all_daylight", "excluding_labelled_outage", "observed_alert_frequency", "observed_alert_frequency_outside_labels", "injection", "labelled_outages", "exclusions", "window_error")}, default=str, indent=1))
