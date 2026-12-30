# Audit findings and corrections

Tests are in `tests/backend/test_audit.py` (named `test_01…` to `test_12…`) unless stated.

| # | Severity | Root cause | Correction | Main files | Remaining limits |
|---|---|---|---|---|---|
| 1 | Critical | The forecast route called an XGBoost-only function for every model | `ModelAdapter` with one way to predict, explain and describe any model. An explanation that fails becomes a status; the forecast is kept. Physics mode says that a trained model exists but was not used | `adapter.py`, `explain.py`, `api_platform.py` | Forests and support vectors are explained by sampling, which is approximate and labelled so. Forecasting networks are research models and cannot be activated |
| 2 | Critical | Expected and measured energy were added up separately | One rule, `insight.comparable`: only hours with both values, everywhere. Net gap and hourly shortfall are separate. Projections use the weather record, not hours × 8,766 | `insight.py`, `api_platform.py`, `reporting.py` | The range of a total rests on one calibration half-year |
| 3 | High | Downtime changed only the yearly total | One hourly result with an availability schedule (spread, one stretch, random with a seed); days, months and year are sums of it, in plant-local time | `engineering.py` | Whole plant on or off; no partial inverter outages |
| 4 | Critical | Tables averaged seeds, intervals used one seed | Per-hour loss averaged over five fixed seeds feeds means, intervals and rankings. One-seed and ensemble values are shown separately. Holm correction, effect size, block-length check, optional seed resampling | `evalstats.py`, `studies.py`, `lab.py` | Five seeds describe seed variation only roughly |
| 5 | Critical | Observed days were treated as neighbours; partial days counted as days | Complete plant-local calendar; blocks keep missing dates with zero weight; daily energy uses complete days only; five cohorts | `evalstats.py`, `studies.py` | Gaps are not random; cohorts show the effect but cannot remove it |
| 6 | High | A filter removed the rows that the experiment compares | Each experiment declares what it accepts. The control is off with a reason, the server refuses it, and empty groups give a structured answer, never NaN | `lab.py`, `studies.py`, `evalstats.py` | |
| 7 | Critical | Results stored only one data checksum | Every result has a record of origin: Git commit, hash of the scientific code, all data files, settings, seeds, packages, computer, own checksum. Nine statuses; unchanged data alone is never called current | `provenance.py`, `run_research_experiments.py` | A result made on another computer can differ slightly |
| 8 | High | Training read the live plant when the job started | The recipe is frozen and hashed at submission. If the plant changed meanwhile, the model is trained as submitted and not activated by itself | `lab.py`, `workspace.py` | A changed program version refuses old recipes by design |
| 9 | High | Workers waited 60 s for a shared database and hid its errors | Built once by a separate process, published with one rename, failure text shown at once, time limit adjustable, threads limited per worker | `tests/backend/conftest.py` | |
| 10 | High | Only the first plant came from the address | Plant, source and dates live in the address: refresh, back, forward and copied links agree. Invalid values are explained | `frontend/src/state.tsx`, `e2e/platform.spec.ts` | |
| 11 | Critical | Text named the winner in advance; provider tests were shared by all plants | Winners, ties and uncertain differences are computed. Year questions are calculated for that year; stored studies are labelled as fixed benchmarks and only used for the plant they came from. Provider tests belong to a plant, place and endpoint; tokens appear only as a hash | `copilot.py`, `api_platform.py` | Rule-based. Unusual wording may not be understood |
| 12 | Critical | Seven-day scores reused start times made for 24 hours | Start times are built for each of seven horizons; every target lies inside its half-open period. Error up to a horizon and error at exactly a horizon are separate | `forecasting.py` | Past satellite values are assumed to be available at once |

## Other remarks of the audit

- **Shared cleaning with NSRDB:** replaced by a rule that uses only the meter and the sun's height. Experiment 15 compares four rules.
- **2023 is not a blind test:** renamed "retrospective holdout". A real blind period, 2024 and 2025, was opened after protocol 2 was committed.
- **Drift is conditional on removing downtime:** stated in experiments 14 and 29.
- **Docker certificate error:** a proxy certificate can be added in `docker/certs`; certificate checks stay on. Not built here, because Docker is not installed.
