"""Rebuild the packaged real case from its public sources (needs internet).

  python scripts/prepare_data.py            # download, extract, write data/real + manifest
  python scripts/prepare_data.py --verify   # offline: re-check packaged checksums only

Meter  : PVDAQ / 2023 Solar Data Prize system 2107, revenue-grade 15-min AC power (kW, mean)
Weather: NSRDB v4.0.0 aggregated GOES product, single nearest pixel, 30-min UTC samples
The NSRDB yearly files are ~1.6 TB each; only the chunks holding one pixel are read.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import sys
import time
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "real"
CACHE = ROOT / ".cache"
PVDAQ = "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/"
METER_FILE = "data/2107_meter_15m_data.csv"
META_FILE = "metadata/2107_system_metadata.json"
NSRDB = "nrel-pds-nsrdb/GOES/aggregated/v4.0.0/nsrdb_{year}.h5"
YEARS = [2019, 2020, 2021, 2022]
GID = 141369                     # nearest pixel, found by bisecting /meta; re-checked below
SITE = (38.996306, -122.134111)
VARS = ["ghi", "dni", "dhi", "clearsky_ghi", "air_temperature", "wind_speed", "fill_flag"]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fetch(rel: str) -> Path:
    dest = CACHE / Path(rel).name
    dest.parent.mkdir(exist_ok=True)
    if not dest.exists():
        with urllib.request.urlopen(PVDAQ + rel, timeout=60) as r:
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(r.read())
            tmp.replace(dest)
    return dest


def nsrdb_part(args: tuple[int, str]) -> tuple[int, str, list, list, tuple]:
    """Read one variable of one year; cached so an interrupted run resumes."""
    year, var = args
    cached = CACHE / f"nsrdb_{year}_{var}.json"
    if cached.exists():
        d = json.loads(cached.read_text())
        return year, var, d["time"], d["values"], tuple(d["pixel"])
    import fsspec
    import h5py
    for attempt in range(4):
        try:
            fs = fsspec.filesystem("s3", anon=True)
            with fs.open(NSRDB.format(year=year), "rb", block_size=1 << 18, cache_type="blockcache") as f:
                h = h5py.File(f, "r")
                ds = h[var]
                scale = float(ds.attrs.get("scale_factor", ds.attrs.get("psm_scale_factor", 1.0)))
                vals = (ds[:, GID].astype(float) / scale).round(3).tolist()
                m = h["meta"][GID]
                px = (float(m["latitude"]), float(m["longitude"]), int(m["elevation"]))
                times = [t.decode() for t in h["time_index"][:]]
            break
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    cached.write_text(json.dumps({"time": times, "values": vals, "pixel": px}))
    return year, var, times, vals, px


def write_gz(path: Path, text: str) -> None:
    buf = io.BytesIO()               # mtime=0 -> byte-identical rebuilds
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
        g.write(text.encode())
    path.write_bytes(buf.getvalue())


def verify() -> int:
    man = json.loads((OUT / "manifest.json").read_text())
    bad = 0
    for rel, f in man["files"].items():
        ok = (ROOT / rel).exists() and sha(ROOT / rel) == f["sha256"]
        print(("OK  " if ok else "BAD ") + rel)
        bad += not ok
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    if a.verify:
        return verify()
    OUT.mkdir(parents=True, exist_ok=True)
    meter_src, meta_src = fetch(METER_FILE), fetch(META_FILE)

    # Meter: a verbatim row subset (original labels and values), never edited.
    lines = meter_src.read_text().splitlines()
    keep = [x for x in lines[1:] if YEARS[0] <= int(x[:4]) <= YEARS[-1] or x.startswith(f"{YEARS[-1]+1}-01-01 00:00")]
    write_gz(OUT / "pvdaq_2107_meter_2019_2022.csv.gz", "\n".join([lines[0], *keep]) + "\n")
    (OUT / "pvdaq_2107_metadata.json").write_bytes(meta_src.read_bytes())

    jobs = [(y, v) for v in VARS for y in YEARS]
    got: dict = {}
    pixel = None
    with ProcessPoolExecutor(a.workers) as ex:
        for y, v, t, vals, px in ex.map(nsrdb_part, jobs):
            got[(y, v)] = (t, vals)
            assert pixel in (None, px), f"NSRDB pixel moved between years: {pixel} vs {px}"
            pixel = px
            print("nsrdb", y, v, len(vals), flush=True)
    assert abs(pixel[0] - SITE[0]) < 0.05 and abs(pixel[1] - SITE[1]) < 0.05
    rows = ["time_utc," + ",".join(VARS)]
    for y in YEARS:
        for i, t in enumerate(got[(y, VARS[0])][0]):
            rows.append(t[:16].replace(" ", "T") + "Z," + ",".join(f"{got[(y, v)][1][i]:g}" for v in VARS))
    write_gz(OUT / "nsrdb_v4_gid141369_2019_2022.csv.gz", "\n".join(rows) + "\n")

    now = datetime.now(UTC).isoformat(timespec="seconds")
    files = {f"data/real/{p.name}": {"sha256": sha(p), "bytes": p.stat().st_size}
             for p in sorted(OUT.iterdir()) if p.name != "manifest.json"}
    manifest = json.loads((ROOT / "scripts" / "manifest_template.json").read_text())
    manifest["retrieved_at"] = now
    manifest["satellite"]["pixel"] = {"gid": GID, "latitude": round(pixel[0], 4), "longitude": round(pixel[1], 4), "elevation_m": pixel[2]}
    manifest["upstream_files"] = {PVDAQ + METER_FILE: {"sha256": sha(meter_src), "bytes": meter_src.stat().st_size},
                                  PVDAQ + META_FILE: {"sha256": sha(meta_src), "bytes": meta_src.stat().st_size}}
    manifest["files"] = files
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
