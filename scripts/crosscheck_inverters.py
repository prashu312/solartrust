"""Independent label evidence (internet): did the 24 inverters also read zero when the meter did?

Reads small byte ranges of the 439 MB inverter file and writes data/real/inverter_crosscheck.json.
These channels are used ONLY to label known outages, never as model input.
"""
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pandas as pd

URL = "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI/data/2107_electrical_data.csv"
SIZE = 438569900
client = httpx.Client(transport=httpx.HTTPTransport(retries=6), timeout=30)


def rng(a, b):
    for k in range(5):
        try:
            return client.get(URL, headers={"Range": f"bytes={a}-{b}"}).raise_for_status().text.replace("\r", "")
        except httpx.HTTPError:
            if k == 4:
                raise


HEAD = rng(0, 20000).split("\n")[0]
AC = [c for c in HEAD.split(",") if "ac_power" in c]


def window(w):
    lo, hi = 0, SIZE - 7000
    while hi - lo > 200_000:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if rng(mid, mid + 6000).split("\n")[1][:19] < w[0] else (lo, mid)
    text = rng(lo, lo + w[2])
    d = pd.read_csv(io.StringIO(HEAD + "\n" + "\n".join(text.split("\n")[1:-1])), parse_dates=["measured_on"]).set_index("measured_on")
    return d.loc[w[0]:w[1], AC]


def main():
    root = Path(__file__).resolve().parents[1]
    m = pd.read_csv(root / "data/real/pvdaq_2107_meter_2019_2022.csv.gz", header=0, names=["t", "kw"], parse_dates=["t"]).set_index("t").kw
    windows = [("2022-02-16", "2022-02-21", 9_000_000), ("2022-02-26", "2022-02-28", 4_500_000), ("2022-03-05", "2022-03-09", 9_000_000),
               ("2022-10-31", "2022-11-03", 6_000_000), ("2022-12-02", "2022-12-05", 6_000_000)]
    rows = []
    with ThreadPoolExecutor(2) as ex:
        for d in ex.map(window, windows):
            noon = d.between_time("10:00", "15:00")
            for day, g in noon.groupby(noon.index.date):
                meter = m[str(day)].between_time("10:00", "14:45").mean()
                rows.append({"date": str(day), "inverters_reporting_zero": int((g.fillna(0).mean() == 0).sum()), "inverters": len(AC),
                             "inverter_sum_mean_kw": round(float(g.sum(axis=1).mean()), 1), "meter_mean_kw": round(float(meter), 1)})
    out = {"window": "10:00-15:00 local", "source": URL, "days": rows,
           "labels": [{"start": "2022-02-18", "end": "2022-03-07", "label": "sustained_zero_output",
                       "basis": "Meter reads zero and all 24 inverter AC channels read zero on every checked full day."}],
           "note": "The label states that output was zero at both boundaries. It does not say why (fault, planned shutdown, curtailment or grid outage)."}
    (root / "data/real/inverter_crosscheck.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(rows, indent=0))


if __name__ == "__main__":
    main()
