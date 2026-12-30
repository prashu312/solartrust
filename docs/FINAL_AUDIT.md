# Final audit

30 December 2026. Commit numbers refer to the earlier history, which is not part of this public copy. This is the author's own check, not an independent review.

## Verdict

All 12 findings are corrected, each with tests that fail on the old behaviour. The main answer did not change: NSRDB is within the 14.12 kW margin and NASA POWER is not. It now rests on correct statistics and on two years of data that were opened only after the rules were committed. Several smaller claims became weaker.

## What changed in the results

| Quantity | Before (protocol 1) | Now (protocol 2) | Why |
|---|---|---|---|
| NSRDB extra error, 2022 | +9.7 (6.1 to 13.0) | +9.3 (6.1 to 12.4) | Five seeds, calendar blocks, neutral cleaning |
| NSRDB extra error, January to October 2023 | +9.6 (6.5 to 12.6) | +8.3 (5.4 to 11.1) | the same |
| NASA POWER extra error, January to October 2023 | +21.3 (16.8 to 26.0) | +20.9 (16.6 to 25.5) | the same |
| **NSRDB extra error, 2024 and 2025 (blind)** | none | **+8.8 (5.8 to 11.6)** | New data |
| 30% loss flagged with NSRDB | 33% | **18%** | NSRDB no longer removes its own difficult hours from calibration |
| 30% loss flagged with ground sensors | 56% | 58% | 614 days instead of 609 |
| 90% range with NSRDB, 2023 | 89.6% | 89.8% | |
| Best method a day ahead, 2023 | 77.7 kW | 75.9 kW | Targets no longer leave their period |
| Sensor availability in suspected downtime | 58% | 41% | Neutral definition of downtime |
| 2023 called | unseen | retrospective holdout | It had been looked at |

The audit's corrected numbers were not used as targets.

## Weak points that remain

1. **One plant** answers the main question.
2. **The margin** was chosen in version 1 after validation results were visible. At 1% NSRDB fails.
3. **After November 2024**, when the site sensor began to sample every 15 minutes, NSRDB's interval (6.3 to 14.9 kW) crosses the margin.
4. **No confirmed faults.** All detection rates are for artificial faults.
5. **The commit order is local evidence.** Nobody outside stamped the time, and this public copy does not contain that history.
6. **Moderate faults and sensors that read low** are mostly not noticed with satellite data on single days.
7. **Issued weather forecasts** were not archived, so real forecast accuracy is unknown.

## Not run here

Docker, macOS, Linux, the GitHub checks, a live inverter, a real local language model, a 200-trial search, and many users at once. See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## Evidence

| Claim | Where |
|---|---|
| Findings, causes, corrections | [REMEDIATION_TRACKER.md](REMEDIATION_TRACKER.md) |
| State before | [BASELINE_AUDIT.md](BASELINE_AUDIT.md) |
| Test runs | [TESTING.md](TESTING.md) |
| Every number | [RESULTS.md](RESULTS.md), `data/research/` |
| Old results, unchanged | [history/RESULTS_V1.md](history/RESULTS_V1.md), `data/research/history/protocol-v1/` |
