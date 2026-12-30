"""Import, download, rebuild and check the four-source dataset.

  python scripts/data_tools.py verify             checksums of every file in the package (offline)
  python scripts/data_tools.py quality            record counts, gaps, clock changes, duplicates (offline)
  python scripts/data_tools.py merge              rebuild every hourly value from the original files and compare (offline)
  python scripts/data_tools.py timestamps         test whether readings mark the start or end of an interval (offline)
  python scripts/data_tools.py import             load the verified package into the application database (offline, safe to repeat)
  python scripts/data_tools.py sources            fetch one known day from NASA POWER and compare with the archive (internet)
  python scripts/data_tools.py download NAME DIR  fetch original files: ground, nasa or nsrdb (internet)

Downloads are written to DIR and never replace the verified package.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import hourly, insight

NASA = "https://power.larc.nasa.gov/api/temporal/hourly/point?parameters=ALLSKY_SFC_SW_DWN,T2M,WS2M&community=RE&longitude=-122.134111&latitude=38.996306&start={a}&end={b}&format=JSON&time-standard=UTC"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-script"}), timeout=120) as r:
        return r.read()


def verify() -> int:
    v = hourly.verify_package()
    print(json.dumps({k: v[k] for k in v if not isinstance(v[k], list)}, indent=1, default=str))
    return 0 if v["files_ok"] == v["files"] and v["package_matches_pin"] else 1


def quality() -> int:
    d = hourly.load_complete()
    a, bad = hourly.acceptance(d), 0
    for k, want in hourly.EXPECTED.items():
        bad += a[k] != want
        print(f"{'PASS' if a[k] == want else 'FAIL'}  {k}: {a[k]:,} (documented {want:,})")
    local = d.index.tz_convert(hourly.TZ)
    n = pd.Series(1, d.index).groupby(local.strftime("%Y-%m-%d")).sum()
    print(f"Duplicate hours: {int(d.index.duplicated().sum())}. Days with 23 hours: {', '.join(n.index[n == 23])}. With 25: {', '.join(n.index[n == 25])}.")
    return 1 if bad else 0


def merge() -> int:
    d, r, bad = hourly.load_complete(), hourly.rederive(), 0
    for c in [c for c in r.columns if c in d and pd.api.types.is_numeric_dtype(d[c]) and d[c].dtype != bool]:
        same = bool((d[c].isna() == r[c].isna()).all()) and (d[c].isna().all() or float(np.nanmax(np.abs(d[c].astype(float) - r[c].astype(float)))) < 1e-3)
        bad += not same
        print(f"{'PASS' if same else 'FAIL'}  {c}")
    print(f"{len(r):,} hours rebuilt from original files.")
    return 1 if bad else 0


def sources() -> int:
    p = json.loads(fetch(NASA.format(a="20190615", b="20190616")))["properties"]["parameter"]["ALLSKY_SFC_SW_DWN"]
    s = pd.Series({pd.to_datetime(k, format="%Y%m%d%H", utc=True): v for k, v in p.items() if v != -999}, dtype=float)
    have = hourly.load_complete().nasa_ghi_wh_m2.reindex(s.index)
    diff = float((s - have).abs().max())
    print(f"NASA POWER: {len(s)} hours received for 15 and 16 June 2019 UTC, largest difference from the archive {diff:.3f} Wh/m2.")
    return 0 if len(s) >= 24 and diff < 1 else 1


def download(name: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    if name == "nsrdb":
        print("NSRDB is read from the public GOES v4 archive by scripts/build_holdout_2023.py (needs backend/requirements-prep.txt).")
        return subprocess.run([sys.executable, str(ROOT / "scripts/build_holdout_2023.py"), "--help"]).returncode
    urls = {f"nasa_{y}.json": NASA.format(a=f"{y}0101", b=f"{y}1231") for y in range(2019, 2023)} if name == "nasa" else {u.rsplit("/", 1)[1]: u for k, u in insight.URLS.items() if "pvdaq" in u and u.endswith(".csv")}
    for f, u in urls.items():
        raw = fetch(u)
        (out / f).write_bytes(raw)
        print(f"{f}: {len(raw):,} bytes")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["verify", "quality", "merge", "timestamps", "import", "sources", "download"])
    ap.add_argument("name", nargs="?", choices=["ground", "nasa", "nsrdb"])
    ap.add_argument("out", nargs="?", type=Path)
    a = ap.parse_args()
    if a.command == "download":
        if not a.name or not a.out:
            ap.error("download needs a source name and a folder")
        return download(a.name, a.out)
    if a.command == "timestamps":
        return subprocess.run([sys.executable, str(ROOT / "scripts/check_time_convention.py")]).returncode
    if a.command == "import":
        return subprocess.run([sys.executable, str(ROOT / "scripts/solartrust.py"), "prepare"]).returncode
    return {"verify": verify, "quality": quality, "merge": merge, "sources": sources}[a.command]()


if __name__ == "__main__":
    sys.exit(main())
