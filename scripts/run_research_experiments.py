"""Run the research experiments and store results with a full record of origin (offline).

  python scripts/run_research_experiments.py [name ...]        run and store (default: every experiment)
  python scripts/run_research_experiments.py --reproduce ...   run again and compare with the stored result, without replacing it
  python scripts/run_research_experiments.py --missing         run only what is not current, for example after an interruption
  python scripts/run_research_experiments.py --list            show what exists and whether it is current

Current results are in data/research/. Every run also gets its own folder in artifacts/experiments/, which is never overwritten.
"""
import argparse
import gzip
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import hourly, multisite, provenance, realcase, studies, studies_ext, zoo
from app.config import code_version
from app.insight import clean
from app.pipelines import SOURCES, Site

ALL = {**studies.ALL, **studies_ext.ALL, **multisite.ALL}
TOLERANCE = {"rtol": 1e-4, "atol": 1e-5}


def context():
    return studies.Context(Site.from_spec(realcase.SPEC.as_dict()), hourly.load_complete(), unseen=hourly.load_holdout())


def record(n, c, r, seconds):
    title = {**studies.TITLES, **studies_ext.TITLES, **multisite.TITLES}.get(n, n)
    m = provenance.manifest(n.split("_")[0].upper() if n[0] == "e" else n, title, c, r, seconds, studies.SEEDS, code=n)
    return {"experiment": n, "title": title, "code_version": code_version(), "dataset_sha256": hourly.PACKAGE_SHA256, "split": c.split, "seconds": round(seconds, 1), "result": r, "manifest": m}


def archive(n, rec, c):
    m = rec["manifest"]
    d = ROOT / "artifacts/experiments" / m["experiment_id"] / m["run_id"]
    d.mkdir(parents=True, exist_ok=False)
    dump = lambda f, x: (d / f).write_text(json.dumps(x, indent=1), encoding="utf-8")
    dump("configuration.json", m["configuration"])
    dump("metrics.json", rec["result"])
    dump("environment.json", {k: m[k] for k in ("python_version", "dependency_versions", "operating_system", "cpu_information", "gpu_information", "thread_count")})
    if n in ("e05_substitution", "e03_04_models"):              # enough to recompute every published number
        names = studies.CHOSEN if n == "e05_substitution" else None
        rows = [(zoo_n, s, sd, p, i.isoformat(), y, v) for p in ("test", "unseen") for s in SOURCES for zoo_n in ([names[s]] if names else [k for k in zoo.NAMES if zoo.available(k)])
                for sd, pred in zip(studies.SEEDS, c.predictions(zoo_n, s, p)) for i, y, v in zip(c.part(p).index, c.part(p).actual_ac_kw, pred)]
        with gzip.open(d / "predictions.csv.gz", "wt", encoding="utf-8") as f:
            f.write("model,source,seed,period,hour_start_utc,measured_kw,predicted_kw\n")
            f.writelines(f"{a},{b},{e},{p},{t},{y:.4f},{v:.4f}\n" for a, b, e, p, t, y, v in rows)
    m["artifact_checksums"] = {p.name: provenance.file_sha(p) for p in sorted(d.iterdir())}
    dump("manifest.json", m)
    return d


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="experiment names; default all")
    ap.add_argument("--reproduce", action="store_true")
    ap.add_argument("--missing", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    out = ROOT / "data/research"
    load = lambda n: json.loads((out / f"{n}.json").read_text(encoding="utf-8")) if (out / f"{n}.json").exists() else None
    if a.list:
        for n in ALL:
            s = provenance.assess(load(n))
            print(f"{s['status']:22} {n}  {'; '.join(s['reasons'])}")
        return 0
    bad = [n for n in a.names if n not in ALL]
    if bad:
        ap.error(f"unknown: {', '.join(bad)}. Known: {', '.join(ALL)}")
    c, failed = context(), 0
    todo = [n for n in a.names or list(ALL) if not a.missing or provenance.assess(load(n))["status"] not in ("CURRENT", "REPRODUCED", "NUMERICALLY_DIFFERENT")]
    for n in todo:
        t = time.time()
        try:
            r = json.loads(json.dumps(clean(ALL[n](c)), default=float))
        except Exception as e:  # one failure must not stop the other experiments, but it is reported and counted
            failed += 1
            print(f"FAILED {n}: {type(e).__name__}: {e}", flush=True)
            continue
        s = time.time() - t
        if a.reproduce:
            old = load(n)
            if not old:
                print(f"{n}: nothing stored to compare with")
                continue
            q = provenance.compare(old["result"], r, **TOLERANCE)
            good = q["different"] == 0
            if "manifest" in old:
                old["reproduction"] = {"result_sha256": old["manifest"]["result_sha256"], "within_tolerance": good, "at": provenance.manifest(n, n, c, r, s, studies.SEEDS)["created_at_utc"], "comparison": q, "source_code_hash": provenance.source_hash(),
                                       "summary": f"{q['values_compared'] - q['different']} of {q['values_compared']} numbers equal within 0.01%"}
                (out / f"{n}.json").write_text(json.dumps(old, indent=1) + "\n", encoding="utf-8")
            print(f"{n}: {'REPRODUCED' if good else 'NUMERICALLY_DIFFERENT'} ({q['different']} of {q['values_compared']} differ) in {s:.0f} s", *[f"   {x[0]}: {x[1]} / {x[2]}" for x in q["largest"][:3]], sep="\n", flush=True)
            continue
        rec = record(n, c, r, s)
        archive(n, rec, c)
        (out / f"{n}.json").write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
        print(f"{n}: {s:.0f} s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
