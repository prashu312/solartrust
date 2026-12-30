"""Turns stored experiment results into plain tables. The laboratory page, the CSV files, the reports and docs/RESULTS.md all use these, so they cannot disagree."""
from __future__ import annotations

from . import multisite, studies, studies_ext, zoo
from .pipelines import SOURCE_NAMES, SOURCES

ALL = {**studies.ALL, **studies_ext.ALL, **multisite.ALL}
TITLES = {**studies.TITLES, **studies_ext.TITLES, **multisite.TITLES}
YEAR = {"test": "2022", "unseen": "2023", "blind": "2024-2025"}
GROUPS = {"Main question": ["e39_blind", "e05_substitution", "e36_margins", "e16_complete_days", "e15_exclusions"], "Weather sources": ["e01_sources", "e02_physics", "e07_flags", "e17_fusion", "e09_conditions"],
          "Models": ["e03_04_models", "e18_seeds", "e06_ablation", "e24_regularization", "e25_ensembles", "e20_selfsupervised", "e27_pareto", "e12_cost"], "Uncertainty and forecasts": ["e10_uncertainty", "e26_uncertainty", "e13_forecasting", "e19_deep"],
          "Faults and sensors": ["e08_faults", "e21_detectors", "e22_missing_inputs", "e23_corruption", "e37_sensor_outage", "e28_economics"], "Change over time": ["e11_degradation", "e14_drift", "e29_retraining"], "Other plants": ["e30_other_plant", "e31_transfer", "e32_federated", "e33_inverter_graph"], "Needs records": ["e34_causal", "e35_lifetime"], "Checks": ["missingness", "timing"]}


def f(x, d=1):
    return "" if x is None else f"{x:,.{d}f}"


def ci(b, d=1):
    return "" if not b else f"{b['difference']:+.{d}f} ({b['ci'][0]:+.{d}f} to {b['ci'][1]:+.{d}f})"


def yes(x):
    return "Yes" if x else "No"


def T(title, head, rows, note=None):
    return {"title": title, "head": head, "rows": [[str(c) for c in r] for r in rows], "note": note}


def _sub(r, key="satellite"):
    return [f(r["ground_mae"]), f(r["satellite_mae"]), ci(r["extra_error"]), yes(r["non_inferior"])]


SUB = ["Ground model, kW", "Satellite model, kW", "Extra error, kW (95% interval)", "Within 14.12 kW"]


def _blind(r):
    c, e = r["confirmatory"]["nsrdb"], r["exploratory"]
    a = r["second_in_sequence"]
    rows = [["NSRDB (confirmatory)", *_sub(c)], ["NASA POWER" + ("" if a["tested"] else " (not tested: NSRDB did not pass)"), *_sub(a["nasa"])]]
    out = [T("Confirmatory test on data opened after the protocol was fixed", ["System", *SUB], rows, f"{r['matched_hours']:,} matched hours in {r['calendar_months']} months. Loss averaged over five random seeds; true 7-day calendar blocks."),
           T("The same result calculated in other ways, NSRDB", ["Method", "Extra error, kW (95% interval)"], [["Expected over five seeds (primary)", ci(c["extra_error"])], ["Including variation between seeds", ci(c["including_seed_variation"])], ["One seed", ci(c["single_seed"]["extra_error"])], ["Average of five networks", ci(c["ensemble"]["extra_error"])], *[[f"Blocks of {k} days", f"{v[0]:+.1f} to {v[1]:+.1f}"] for k, v in c["block_length_sensitivity"].items()]]),
           T("Margins", ["Share of AC limit", "Margin, kW", "NSRDB within", "NASA within"], [[f"{x['pct_of_ac_limit']}%", f(x["margin_kw"], 2), yes(x["non_inferior"]), yes(y["non_inferior"])] for x, y in zip(c["margin_sensitivity"], a["nasa"]["margin_sensitivity"])], "2% was fixed in advance."),
           T("By sampling interval of the site sensor", ["Period", "Hours", "System", *SUB], [[k, f"{v['hours']:,}", SOURCE_NAMES[s], *_sub(v[s])] for k, v in e["by_irradiance_sampling"].items() for s in ("nsrdb", "nasa")]),
           T("By completeness of the days", ["Cohort", "Hours", "System", *SUB], [[studies.COHORTS[k], f"{v['hours']:,}", SOURCE_NAMES[s], *_sub(v[s])] for k, v in e["cohorts"].items() for s in ("nsrdb", "nasa")]),
           T("Daily energy, complete days only", ["Source", "Mean absolute error, kWh"], [[SOURCE_NAMES[s], f(e["daily_energy"]["mae_kwh"][s], 0)] for s in SOURCES], f"{e['daily_energy']['complete_days']} complete days with {f(e['daily_energy']['mean_daily_energy_kwh'], 0)} kWh on average.")]
    for s in SOURCES:
        rows = sorted((x for x in e["models"] if x["source"] == s), key=lambda x: x["blind"]["mae"])
        out.append(T(f"All models, {SOURCE_NAMES[s]}", ["Model", "MAE kW", "Seed spread", "RMSE", "Bias", "R²", "Against physics, kW", "Holm p"], [[x["name"], f(x["blind"]["mae"]), f(x["blind"]["mae_seed_sd"], 2), f(x["blind"]["rmse"]), f"{x['blind']['bias']:+.1f}", f(x["blind"]["r2"], 3), ci(x["blind"]["versus_physics"]), f((x["blind"]["versus_physics"] or {}).get("p_holm"), 3)] for x in rows], "Exploratory."))
    out += [T("Did the ranges hold?", ["Source", "80% aim", "90% aim", "95% aim"], [[SOURCE_NAMES[s], *(f(e["range_coverage_pct"][s][k]) + "%" for k in ("0.8", "0.9", "0.95"))] for s in SOURCES], "Calibrated in 2021, three to four years earlier."),
            T("Error by sky", ["Sky", "Hours", *SOURCE_NAMES.values()], [[k, f"{v['n']:,}", *(f(v[s]) for s in SOURCES)] for k, v in e["by_sky"].items()])]
    return out


def _models(r):
    out = []
    for s in SOURCES:
        rows = sorted((x for x in r["rows"] if x["source"] == s), key=lambda x: x["unseen"]["mae"])
        out.append(T(SOURCE_NAMES[s], ["Model", "Family", "Validation MAE", "2022 MAE", "2023 MAE", "Seed spread 2023", "One seed 2023", "Average of seeds 2023", "RMSE 2023", "Bias 2023", "R² 2023", "Against physics 2023, kW", "Holm p", "Outside limits before clipping"],
                     [[x["name"], x["family"], f(x["validation"]["mae"]), f(x["test"]["mae"]), f(x["unseen"]["mae"]), f(x["unseen"]["mae_seed_sd"], 2), f(x["unseen"]["single_seed_mae"]), f((x["unseen"]["ensemble"] or {}).get("mae")), f(x["unseen"]["rmse"]), f"{x['unseen']['bias']:+.1f}", f(x["unseen"]["r2"], 3), ci(x["unseen"]["versus_physics"]) or "reference", f((x["unseen"]["versus_physics"] or {}).get("p_holm"), 3), f(x["unseen"]["outside_limits_before_clipping_pct"]) + "%"] for x in rows]))
    out.append(T("Does physics help learning?", ["Question", "Year", *SOURCE_NAMES.values()], [[p["question"], YEAR[k], *(ci(p[s][k], 2) for s in SOURCES)] for p in r["paired"].values() for k in ("test", "unseen")], "Negative favours physics."))
    return out


def _e05(r):
    rows = [[SOURCE_NAMES[s], YEAR[k], *_sub(x), f"{x['extra_error']['upper_one_sided_95']:.1f}", ci(x["single_seed"]["extra_error"]), ci(x["ensemble"]["extra_error"])] for s in ("nsrdb", "nasa") for k in ("test", "unseen") for x in (r["results"][s][k],)]
    e = [[SOURCE_NAMES[s], YEAR[k], f(x["ground_daily_energy_mae_kwh"], 0), f(x["daily_energy_mae_kwh"], 0), x["complete_days"]] for s in ("nsrdb", "nasa") for k in ("test", "unseen") for x in (r["results"][s][k],)]
    a = r["availability"]
    return [T("Extra error of a satellite-only system", ["Satellite", "Year", *SUB, "One-sided 95% limit", "One seed", "Average of five models"], rows, f"Models: {', '.join(f'{SOURCE_NAMES[s]}: {zoo.NAMES[m]}' for s, m in r['models'].items())}. Primary value: expected over five random seeds."),
            T("Daily energy on complete days", ["Satellite", "Year", "Ground model error, kWh", "Satellite model error, kWh", "Days"], e),
            T("Availability", ["", "Ground sensor", "Satellites"], [["Daylight hours with a meter reading", f(a["ground_available_pct"]) + "%", f(a["satellite_available_pct"]) + "%"], [f"In suspected downtime ({a['downtime_hours']} hours)", f(a["ground_available_in_downtime_pct"]) + "%", f(a["satellite_available_in_downtime_pct"]) + "%"]])]


def _fore(r):
    out = []
    for p in ("test", "unseen"):
        for w, lab in (("scores", "average over all hours up to the horizon"), ("exact", "error at exactly this lead")):
            hs = list(r[w][p])
            ms = [x["model"] for x in r[w][p][hs[0]]]
            get = {h: {x["model"]: x for x in r[w][p][h]} for h in hs}
            out.append(T(f"{YEAR[p]}: {lab}, MAE kW", ["Model", "Future weather", *(f"{h} h" for h in hs)], [[m, "known (oracle)" if "oracle" in get[hs[0]][m]["weather"] else "unknown", *(f(get[h][m]["mae"]) if m in get[h] else "" for h in hs)] for m in ms]))
    out.append(T("Against the simple reference, 24-hour window", ["Model", "2022", "2023"], [[x["model"], ci(x.get("versus_naive")), ci(next(y for y in r["scores"]["unseen"]["24"] if y["model"] == x["model"]).get("versus_naive"))] for x in r["scores"]["test"]["24"] if x.get("versus_naive")], "Difference from 'same hour yesterday'. Negative is better."))
    out.append(T("Start times and boundaries", ["Year", "Horizon", "Start times", "Last target", "Period ends", "Hours scored", "Hours with a reading"], [[YEAR[p], f"{h} h", v["origins"], v["last_target"][:16], v["period_end"][:16], f"{v['targets_scored']:,}", f"{v['targets_with_reading']:,}"] for p in r["origins"] for h, v in r["origins"][p].items()], "Times in UTC. Every target lies before the end of its period."))
    return out


def tables(name: str, r: dict) -> list[dict]:
    """Tables of one result. An unavailable experiment gives its reason instead."""
    if r.get("status") in ("BLOCKED_BY_DATA", "insufficient_data"):
        rows = [["Missing", r.get("missing") or r.get("reason")]]
        if "placebo" in r:
            p = r["placebo"]
            rows += [["Random dates tested", p["random_dates"]], ["False effects", f"{p['false_effects_pct']:.0f}% (5% expected)"]]
        rows += [["Implemented and tested", x] for x in r.get("implemented", [])]
        return [T("Status", ["", ""], rows, r.get("note"))]
    P = ("test", "unseen")
    n = r.get("note")
    if name == "e39_blind":
        return _blind(r)
    if name == "e05_substitution":
        return _e05(r)
    if name == "e03_04_models":
        return _models(r)
    if name in ("e13_forecasting",):
        return _fore(r)
    if name == "e01_sources":
        return [T("Irradiance on the panels against the ground sensor", ["Source", "Hours", "MAE W/m²", "RMSE", "Bias", "Correlation"], [[SOURCE_NAMES[s], f"{x['n']:,}", f(x["mae"]), f(x["rmse"]), f"{x['bias']:+.1f}", f(x["correlation"], 3)] for s in ("nasa", "nsrdb") for x in (r["sources"][s]["overall"],)], f"NASA minus NSRDB: {ci(r['nasa_minus_nsrdb'])} W/m². {n}"),
                T("By year", ["Year", "NASA MAE", "NSRDB MAE"], [[y, f(r["sources"]["nasa"]["by_year"][y]["mae"]), f(r["sources"]["nsrdb"]["by_year"][y]["mae"])] for y in r["sources"]["nasa"]["by_year"]])]
    if name == "e02_physics":
        s = r["sensitivity"]
        return [T("Physics only", ["Pipeline", "Irradiance", "Weather", "MAE 2022", "MAE 2023", "Bias 2023"], [[k, v["irradiance"], v["meteorology"], f(v["test"]["mae"]), f(v["unseen"]["mae"]), f"{v['unseen']['bias']:+.1f}"] for k, v in r["combinations"].items()]),
                T("Model choices, validation MAE", ["Choice", "NASA", "NSRDB"], [[k, f(v["nasa"]), f(v["nsrdb"])] for k, v in s["transposition"].items()], "Sky model for tilting. Hay-Davies is used.")]
    if name == "e06_ablation":
        return [T(SOURCE_NAMES[s], ["Variant", "MAE 2022", "MAE 2023", "Change 2023, kW"], [[x["variant"], f(x["test"]), f(x["unseen"]), ci(x.get("unseen_change")) or "reference"] for x in r[s]]) for s in SOURCES]
    if name == "e07_flags":
        return [T(f"{YEAR[p]}", ["Hours", "Count", "Trained on all", "Trained without filled", "Ground model, same hours"], [[g, f"{r[p]['trained_on_all'][g]['n']:,}", *(f(r[p][k][g]["mae"]) for k in ("trained_on_all", "trained_on_unflagged", "ground_model_same_hours"))] for g in ("unflagged", "flagged", "all")] if r[p].get("status") == "ok" else [["", "", r[p].get("reason"), "", ""]], n) for p in P]
    if name == "e08_faults":
        k = list(r["faults"])
        return [T(f"Share of {r['days']} complete days flagged", ["Detector", *k, "No fault"], [[d, *(f"{r['faults'][q][d]['detected_pct']:.0f}%" if d in r["faults"][q] else "" for q in k), f"{r['baseline_alert_pct'][d]:.1f}%"] for d in r["baseline_alert_pct"]], "Artificial faults. Every threshold allows 5% alarms on calibration days."),
                T("A loss that grows by 1% a day", ["Detector", "Median days to an alarm", "Found within 40 days"], [[d, f(v["median_days"], 0) if v["median_days"] <= 40 else "over 40", f(v["found_pct"], 0) + "%"] for d, v in r["gradual_1pct_per_day"].items()])]
    if name == "e09_conditions":
        return [T(f"By {k}, {YEAR[p]}", [k.capitalize(), "Hours", *SOURCE_NAMES.values()], [[g, f"{v['n']:,}", *(f(v[s]) for s in SOURCES)] for g, v in r[p][k].items()]) for p in P for k in ("sky", "season", "irradiance", "temperature")]
    if name == "e10_uncertainty":
        return [T("Share of hours inside the range", ["Source", "Aim", "Conformal 2022", "Conformal 2023", "Width 2023, kW", "Quantile model 2023", "Width 2023, kW"], [[SOURCE_NAMES[s], f"{float(L):.0%}", f(r[s]["test"][L]["conformal"]["coverage_pct"]) + "%", f(r[s]["unseen"][L]["conformal"]["coverage_pct"]) + "%", f(r[s]["unseen"][L]["conformal"]["mean_width_kw"], 0), f(r[s]["unseen"][L]["quantile"]["coverage_pct"]) + "%", f(r[s]["unseen"][L]["quantile"]["mean_width_kw"], 0)] for s in SOURCES for L in ("0.8", "0.9", "0.95")])]
    if name == "e11_degradation":
        return [T("Change of weather-corrected output, % a year", ["Source", "Year on year", "95% interval", "Theil-Sen", "Huber", "Days"], [[SOURCE_NAMES[s], f"{x['year_on_year_pct']:+.2f}", f"{x['year_on_year_ci'][0]:+.2f} to {x['year_on_year_ci'][1]:+.2f}", f"{x['theil_sen_pct']:+.2f}", f"{x['huber_pct']:+.2f}", x["days"]] for s in SOURCES for x in (r["sources"][s],)], n)]
    if name == "e12_cost":
        return [T("Measured on the development laptop, CPU only", ["Model", "Training, s", "Prediction, ms per 1,000 h", "Size, KB", "Python memory, MB"], [[x["name"], f(x["train_seconds"], 2), f(x["predict_ms_per_1000_hours"]), f(x["stored_kb"], 0), f(x["python_peak_mb"], 0)] for x in r["rows"]], n)]
    if name == "e14_drift":
        c = r["challenger"]
        return [T("Drift", ["Check", "Result"], [["ADWIN alarms on daily error", "none" if r["adwin_alarms"] == [] else r["adwin_alarms"]], ["Error in 2023 without retraining", f(c["champion_mae"])], ["Error in 2023 with 2021 added", f(c["challenger_mae"])], ["Difference", ci(c["difference"], 2)]], "Suspected downtime is removed before this check, so it describes the plant while it runs.")]
    if name == "e15_exclusions":
        return [T("Results under each cleaning rule", ["Rule", "What it does", "Training hours removed", "Year", "Same model: ground", "NASA", "NSRDB", "NSRDB extra error, kW", "Within margin", "NASA extra error, kW", "Within margin"],
                  [[k, r["about"][k], v["training_hours_removed"], YEAR[p], *(f(v["same_model_mae"][p][s]) for s in SOURCES), ci(v["substitution"][p]["nsrdb"]["extra_error"]), yes(v["substitution"][p]["nsrdb"]["non_inferior"]), ci(v["substitution"][p]["nasa"]["extra_error"]), yes(v["substitution"][p]["nasa"]["non_inferior"])] for k, v in r["rules"].items() for p in P], n)]
    if name == "e16_complete_days":
        return [T("The main question in each cohort", ["Cohort", "Year", "Hours", "Days", "System", *SUB], [[r["cohorts"][k], YEAR[p], f"{v[p]['hours']:,}", v[p]["days"], SOURCE_NAMES[s], *_sub(v[p][s])] for k, v in r["results"].items() for p in P if "hours" in v[p] for s in ("nsrdb", "nasa")]),
                T("Calendar coverage", ["Year", "Days", "Complete", "Partial", "No common hour", "Daylight hours", "Matched", "Coverage"], [[YEAR[p], v["calendar_days"], v["complete_days"], v["partial_days"], v["days_without_match"], f"{v['daylight_hours']:,}", f"{v['matched_hours']:,}", f(v["coverage_pct"]) + "%"] for p, v in r["coverage"].items()]),
                T("Are incomplete days different?", ["Year", "Quantity", "Complete days", "Incomplete days", "Standardized difference"], [[YEAR[p], {"sun": "Sunlight, W/m²", "clear": "Share of cloudless", "temp": "Temperature, °C", "meter": "Output, kW"}[k], f(x["complete_days_mean"], 2), f(x["incomplete_days_mean"], 2), f"{x['standardized_difference']:+.2f}"] for p, v in r["missingness"].items() for k, x in v.items()], n)]
    if name == "e17_fusion":
        return [T(f"{YEAR[p]}", ["Input", "MAE kW", "Against NSRDB alone, kW", "Extra error over ground, kW", "Within 14.12 kW"], [[k, f(v["mae"]), ci(v["against_nsrdb"]) or "reference", ci(v["against_ground"]["extra_error"]), yes(v["against_ground"]["non_inferior"])] for k, v in r["results"][p].items()], f"Weight of NSRDB from validation: {r['weight_of_nsrdb']:.2f}. {n}") for p in P]
    if name == "e18_seeds":
        return [T(f"{SOURCE_NAMES[s]}, 2023", ["Model", "Mean MAE", "Seed spread", "Best seed", "Worst seed", "Average of five", "Interval, time only", "Interval, time and seeds"], [[x["name"], f(x["mean"]), f(x["seed_sd"], 2), f(min(x["seed_maes"])), f(max(x["seed_maes"])), f(x["ensemble_mae"]), f"{x['interval_time'][0]:+.1f} to {x['interval_time'][1]:+.1f}", f"{x['interval_time_and_seeds'][0]:+.1f} to {x['interval_time_and_seeds'][1]:+.1f}"] for x in r["rows"] if x["source"] == s and x["period"] == "unseen"], n) for s in SOURCES]
    if name == "e19_deep":
        ms = list(r["summary"]["test"]["24"])
        return [T(f"{YEAR[p]}: average over the window, MAE kW (spread over {len(r['seeds'])} seeds)", ["Model", *(f"{h} h" for h in r["summary"][p])], [[m, *(f(v[m]["mean"]) + (f" ± {v[m]['sd']:.1f}" if v[m]["sd"] else "") for v in r["summary"][p].values())] for m in ms]) for p in P] + [T("80% range of the Temporal Fusion Transformer, first 24 hours", ["Year", "Achieved", "Width, kW"], [[YEAR[p], f(v["coverage_pct"]) + "%", f(v["mean_width_kw"], 0)] for p, v in r["tft_interval"].items()], n)]
    if name == "e20_selfsupervised":
        return [T(f"{YEAR[p]}, MAE kW", ["Labelled days", "Share", "From scratch", "Pretrained, then tuned", "Pretrained, encoder fixed", "Tuned minus scratch"], [[x["labelled_days"], f"{x['labelled_share_pct']:.0f}%", *(f(x[p][k]) for k in ("scratch", "fine-tuned", "fixed encoder")), ci(x[p]["fine_tuned_minus_scratch"])] for x in r["rows"]], f"Physics alone: {f(r['physics_mae'][p])} kW. {n}") for p in P]
    if name == "e21_detectors":
        k = list(r["faults"])
        d = r["lasting_loss_delay_days"]
        return [T(f"Share of {r['days']} days flagged", ["Detector", *k, "No fault"], [[q, *(f"{r['faults'][z][q]['recall_pct']:.0f}%" for z in k), f(r["baseline_alert_pct"][q]) + "%"] for q in r["baseline_alert_pct"]]),
                T("Quality for a 30% loss", ["Detector", "Missed", "ROC AUC", "PR AUC, half the days faulty", "Precision if 5% of days are faulty", "F1 if 5%"], [[q, f(v["missed_pct"], 0) + "%", f(v["roc_auc"], 2), f(v["pr_auc_if_half_the_days_are_faulty"], 2), f(v["precision_pct_if_5pct_of_days_are_faulty"], 0) + "%", f(v["f1_if_5pct"], 2)] for q, v in r["faults"]["30% loss"].items()]),
                T("Days until a lasting loss is noticed", ["Loss", "Rule", "Median days", "Found within 30 days"], [[f"{p}%", q, f(v["median"], 0) if v["median"] <= 30 else "over 30", f(v["found_pct"], 0) + "%"] for p, x in d.items() for q, v in x.items()], f"CUSUM raised a false alarm in {r['cusum_false_alarm_in_30_normal_days_pct']:.0f}% of 30-day stretches without a fault. {n}")]
    if name == "e22_missing_inputs":
        return [T(f"{YEAR[p]}, ground model", ["Situation", "MAE kW", "Change, kW"], [[k, f(v["mae"]), ci(v["change"]) or "reference"] for k, v in r["results"][p].items()], n) for p in P]
    if name == "e23_corruption":
        return [T(f"{YEAR[p]}: a wrong sensor", ["Sensor", "MAE kW", "Bias kW", "Change, kW", "Days on which the satellite exposes it"], [[k, f(v["mae"]), f"{v['bias']:+.1f}", ci(v["change"]) or "reference", f(v["days_noticed_pct"], 0) + "%"] for k, v in r["results"][p].items()]) for p in P] + [T("Is it the sensor or the plant? 2023", ["What really happened", "Called normal", "Called lost generation", "Called sensor fault", "Called both"], [[k, *(f(v[q], 0) + "%" for q in ("normal", "generation", "sensor", "both"))] for k, v in r["confusion"]["unseen"].items()], n)]
    if name == "e24_regularization":
        return [T("NSRDB inputs, five seeds", ["Variant", "Validation MAE", "2022 MAE", "2023 MAE", "Change 2023, kW", "Outside limits 2023", "Output at night, kW", "Epochs"], [[x["variant"], f(x["validation"]["mae"]), f(x["test"]["mae"]), f(x["unseen"]["mae"]), ci(x["unseen"].get("change"), 2) or "reference", f(x["unseen"]["outside_limits_pct"], 2) + "%", f(x["night_output_kw"]), f(x["epochs"], 0)] for x in r["rows"]], n)]
    if name == "e25_ensembles":
        return [T(f"{SOURCE_NAMES[s]}", ["Combination", "2022 MAE", "Change 2022", "2023 MAE", "Change 2023"], [[k, f(v["test"][k]["mae"]), ci(v["test"][k]["change"]) or "reference", f(v["unseen"][k]["mae"]), ci(v["unseen"][k]["change"]) or "reference"] for k in v["test"]], f"Best single model on validation: {v['best_single']}. Stacking weights: " + ", ".join(f"{zoo.NAMES[m]} {w:.2f}" for m, w in v["weights"]["Stacking"].items() if w > .01) + f". {n}") for s, v in r["results"].items()]
    if name == "e26_uncertainty":
        return [T(f"{SOURCE_NAMES[s]}, {YEAR[p]}, 90% aim", ["Method", "Achieved", "Width, kW", "Interval score", "Winter", "Summer", "Dim (0-200)", "Bright (over 800)"], [[m, f(v["coverage_pct"]) + "%", f(v["mean_width_kw"], 0), f(v["interval_score"], 0), f(v["by_season"].get("Winter"), 0) + "%", f(v["by_season"].get("Summer"), 0) + "%", f(v["by_irradiance"].get("0-200 W/m2"), 0) + "%", f(v["by_irradiance"].get("over 800 W/m2"), 0) + "%"] for m, v in x[p]["0.9"].items()], n) for s, x in r["results"].items() for p in P]
    if name == "e27_pareto":
        return [T(SOURCE_NAMES[s], ["Model", "Validation MAE", "2023 MAE", "Training, s", "Size, KB", "On the frontier"], [[x["name"], f(x["validation_mae"]), f(x["unseen_mae"]), f(x["train_seconds"], 2), f(x["stored_kb"], 0), yes(x["on_frontier"])] for x in r["rows"][s]], n) for s in SOURCES]
    if name == "e28_economics":
        k = list(r["rows"][0]["break_even_cost_per_year"])
        return [T("Yearly sensor cost at which both choices are equal, at 0.10 per kWh", ["Loss", "Days to alarm, ground", "Days to alarm, NSRDB", "Extra lost kWh per event", *(f"{q} a year" for q in k)], [[x["loss"], f(x["days_to_first_alarm_ground"]), f(x["days_to_first_alarm_nsrdb"]), f(x["extra_lost_kwh_per_event"], 0), *(f(x["break_even_cost_per_year"][q]["0.1"], 0) for q in k)] for x in r["rows"]], n)]
    if name == "e29_retraining":
        return [T("Error from 2022 to October 2023", ["Policy", "MAE kW", "Change, kW"], [[k, f(v["mae"]), ci(v["change"], 2) or "reference"] for k, v in r["policies"].items()], f"Alarm-driven retraining happened {r['retrained_after_alarm']} times. {n}"),
                T("By quarter", ["Quarter", "Coverage of the 90% range", "Ground sensor present in daylight"], [[k, f(v) + "%", f(r["ground_sensor_availability_pct_by_quarter"][k]) + "%"] for k, v in r["coverage_of_90pct_range_by_quarter"].items()]),
                T("Shift of inputs against the same quarter of 2019 and 2020 (PSI)", ["Quarter", *next(iter(r["input_shift_psi"].values()))], [[k, *(f(x, 2) for x in v.values())] for k, v in r["input_shift_psi"].items()], "Under 0.1 stable, over 0.25 a clear shift.")]
    if name == "e30_other_plant":
        return [T(v["plant"], ["Model", "2022, % of AC limit", "Against physics", "2023, % of AC limit", "Against physics"], [[k, f(v["test"]["models"][k]["mae_pct"], 2), ci(v["test"]["models"][k]["change"], 2) or "reference", f(v["unseen"]["models"][k]["mae_pct"], 2), ci(v["unseen"]["models"][k]["change"], 2) or "reference"] for k in v["test"]["models"]], n) for v in r["plants"].values()]
    if name == "e31_transfer":
        return [T(f"{v['plant']}, 2023, error in % of AC limit", ["Own days", *v["rows"][0]["unseen"]], [[x["own_days"], *(f(q, 2) for q in x["unseen"].values())] for x in v["rows"]], n) for v in r["plants"].values()]
    if name == "e32_federated":
        return [T(v["plant"], ["Training", "2022, % of AC limit", "2023, % of AC limit", "Against local, 2023"], [[k, f(v["test"]["models"][k]["mae_pct"], 2), f(v["unseen"]["models"][k]["mae_pct"], 2), ci(v["unseen"]["models"][k]["change"], 2) or "reference"] for k in v["test"]["models"]], f"{r['rounds']} rounds, {r['total_megabytes']:.2f} MB of weights exchanged, against {r['bytes_if_hours_were_shared'] / 1e6:.1f} MB if all hours were shared once. {n}") for v in r["clients"].values()]
    if name == "e33_inverter_graph":
        k = list(next(iter(r["methods"].values()))["detected_pct"])
        return [T("Weak inverter module found", ["Method", *(f"{q} loss" for q in k), "False alarms", "Right module named, 20%"], [[m, *(f(v["detected_pct"][q], 0) + "%" for q in k), f(v["false_alarm_pct_of_module_days"]) + "%", f(v["right_module_pct"]["20%"], 0) + "%"] for m, v in r["methods"].items()], n)]
    if name == "e36_margins":
        return [T("Verdict by margin", ["System", "Year", "Extra error, kW", "0.5%", "1%", "2% (primary)", "3%", "5%", "Smallest margin passed"], [[SOURCE_NAMES[s], YEAR[p], ci(v["extra_error"]), *(yes(m["non_inferior"]) for m in v["margins"]), f"{v['smallest_margin_kw']:.1f} kW ({v['smallest_margin_pct']:.1f}%)"] for s in ("nsrdb", "nasa") for p, v in r["results"][s].items()], f"The 14.12 kW margin is {r['margin_as_share_of_mean_output_pct']:.1f}% of mean daylight output. {n}")]
    if name == "e37_sensor_outage":
        return [T("Average over nine or fewer start dates in 2022", ["Outage", "Sensor kept working, kW", "Switch to NSRDB, kW", "Past averages, kW", "Energy error: sensor", "NSRDB", "Past averages"], [[f"{k} days", f(m["sensor_kept_working"]), f(m["fallback_nsrdb"]), f(m["past_averages"]), *(f(m[q]) + "%" for q in ("energy_error_sensor_pct", "energy_error_fallback_pct", "energy_error_past_pct"))] for k, v in r["outage_days"].items() for m in (v["mean"],)], f"In the real record the sensor was mostly missing on {r['real_sensor_gaps']['days_mostly_missing']} days in {r['real_sensor_gaps']['number_of_gaps']} gaps, the longest {r['real_sensor_gaps']['longest_days']} days. {n}")]
    if name == "missingness":
        return [T("Daylight hours kept and dropped, 2019 to 2022", ["", "Hours", "NSRDB sunlight, W/m²", "Output, kW", "Suspected downtime"], [[k, f"{r[k]['hours']:,}", f(r[k]["nsrdb_poa_mean"], 0), f(r[k]["meter_mean_kw"], 0), f(r[k]["downtime_pct"]) + "%"] for k in ("kept", "dropped")])]
    if name == "timing":
        return [T("Physics error by meaning of the time label, kW", ["Assumption", *SOURCE_NAMES.values()], [[k, *(f(v[s]) for s in SOURCES)] for k, v in r.items()])]
    raise KeyError(name)


def flat(name: str, r: dict) -> list[list[str]]:
    """All tables of a result one under another, for CSV."""
    out = []
    for t in tables(name, r):
        out += [[t["title"]], t["head"], *t["rows"], *([[t["note"]]] if t["note"] else []), []]
    return out
