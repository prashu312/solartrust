# Baseline before the corrections

State of commit `3e18440`, checked again on this laptop on 26 December 2026 before anything was changed.

| Check | Result here | Independent audit |
|---|---|---|
| Backend tests | 142 of 142 passed, two workers, 73 s | 142 passed serially; 87 passed and 55 set-up errors with two workers under load |
| Interface component tests | 10 of 10 | 10 of 10 |
| Browser tests | 28 of 28 | 28 of 28, three after a retry |
| Dataset checksums | 62 of 62 | Passed |
| Hours 2019 to 2022, matched, strict | 35,064 / 21,934 / 15,986 | The same |

## Findings reproduced

| Issue | What was measured on the old code |
|---|---|
| 1 | Explaining a ridge model raised `AttributeError: 'Pipeline' object has no attribute 'get_booster'` |
| 2 | On 12 May 2023, 14 daylight hours had no meter reading, but 4,930 kWh of expected energy still counted in the daily series |
| 3 | 30 days offline in 2022: yearly total 1,486,776 kWh, sum of months 1,619,920 kWh |
| 5 | 2022: 337 contributing days, 131 incomplete. 2023: 303 and 95 of 304. Matched hours 3,977 and 3,714 |
| 6 | With the strict filter on, no flagged rows were left and NumPy raised empty-mean warnings |
| 12 | 23 seven-day start times pointed into January 2023; 6 of their targets were scored |

Issues 4, 7, 8, 10 and 11 were confirmed by reading the code. Issue 9 did not appear in the two-worker run here; the weakness (a fixed 60-second wait that hid the real error) was visible in the code.

The reviewer's evidence archive (SHA-256 `2d20e5c8…5bf0b22`) contained fresh results for all 15 experiments and a list of numeric differences. Their conclusions are kept in [REMEDIATION_TRACKER.md](REMEDIATION_TRACKER.md).

**Computer:** Windows 11, Intel i5-1334U, 7.7 GB of memory, no GPU used, no Docker.
