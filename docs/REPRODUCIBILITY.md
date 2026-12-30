# Reproducibility

Every result in `data/research/` contains the numbers and a record of origin. The same record is on **Research Laboratory → Reproducibility**.

## What is recorded

Git commit and whether files had local changes; hash of the scientific modules; SHA-256 of the 2019–2022 package, the 2023 file, the 2024–2025 file and the processed table; settings and their hash; protocol version; dates of all periods; random seeds; versions of Python and 12 packages; operating system, processor, threads; run time; checksum of the result.

Each run also gets a folder in `artifacts/experiments/<experiment>/<run>/` that is never overwritten. For experiments 3, 4 and 5 it holds every hourly prediction, so the published errors can be recomputed. This folder is not in Git because of its size.

## Statuses

| Status | Meaning |
|---|---|
| Current | Data, scientific code and checksum all match |
| Reproduced | Run again; every number agreed within 0.01% |
| Numerically different | Run again; some numbers differ slightly. The differences are stored |
| Historical | Kept from protocol 1 |
| Stale code, stale data | Something changed since. The numbers may still be right |
| Invalid checksum, incomplete, failed | Do not use |

## Commands

```powershell
.venv\Scripts\python scripts\run_research_experiments.py --list
.venv\Scripts\python scripts\run_research_experiments.py --reproduce e05_substitution
.venv\Scripts\python scripts\run_research_experiments.py --missing
```

`--reproduce` never replaces a stored result.

## Why numbers can differ

- **Repeated on one computer**, seeds and thread counts are fixed, and results normally agree exactly.
- **On another computer**, neural networks and gradient boosting add numbers in a different order. The audit on Linux found differences up to about 0.11 kW in experiments 3 and 4.
- **Times** always differ and are not compared.
- **Against protocol 1**, differences come from the corrections: five seeds instead of one or three, source-neutral cleaning, calendar blocks and complete days.

## Old results

`data/research/history/protocol-v1/` keeps the 15 results of the first protocol unchanged.
