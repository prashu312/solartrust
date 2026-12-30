# Implementation status

Checked on Windows 11 on 30 December 2026. A feature is **IMPLEMENTED_AND_VERIFIED** only if it was run here and its result was checked by a test or a stored experiment. Test files are in `tests/backend/` and `frontend/e2e/`; the last results are in [TESTING.md](TESTING.md). "yes" under Frontend, Backend and Database means present and verified.

| Status | Meaning |
|---|---|
| IMPLEMENTED_AND_VERIFIED | Run and checked |
| IMPLEMENTED_NOT_EXECUTED | Written, never run here |
| PARTIALLY_IMPLEMENTED | Works with a stated gap |
| BLOCKED_BY_DATA | The method is ready, the records do not exist publicly |
| BLOCKED_BY_CREDENTIALS | Needs a permission or key that we do not have |
| BLOCKED_BY_ENVIRONMENT | This laptop lacks something |
| FAILED_VALIDATION | Tested and did not do its job |
| NOT_IMPLEMENTED | Not built |

## The 16 pages

| Feature | Status | Frontend | Backend | Database | Real data | Model | Tests | Evidence | Remaining limits |
|---|---|---|---|---|---|---|---|---|---|
| Executive Dashboard | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | 2107, 2019 to October 2023 | Physics + XGBoost | `test_dashboard_reference_day…`, `test_02_…`, browser | [page](screenshots/01-dashboard.png) | Blind years are used in research only |
| Plant Management | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Equipment record | n/a | `test_api.py`, browser | [page](screenshots/02-plants.png) | Hourly pages need all four sources |
| Geospatial Intelligence | IMPLEMENTED_AND_VERIFIED | yes | yes | n/a | Yes | n/a | Browser | [page](screenshots/03-geospatial.png) | Street map needs internet; the outline map does not |
| Live Monitoring: replay | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | Physics + XGBoost | Browser: replay | [page](screenshots/04-monitoring.png) | Archived hours, labelled so |
| Live Monitoring: inverter feed | BLOCKED_BY_CREDENTIALS | yes | written | yes | None | n/a | `test_11_provider…`, simulated reply only | `live.py` | Needs an owner's permission and a token |
| Digital Twin | IMPLEMENTED_AND_VERIFIED | yes | yes | n/a | Yes | Physics | `test_digital_twin_physics_responds`, browser | [page](screenshots/05-digital-twin.png) | Row positions are schematic; shade is uniform |
| Energy Forecasting | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Open-Meteo, live | Physics, or any active model | `test_01_…`, browser | [page](screenshots/06-forecasting.png) | Accuracy of issued forecasts is unknown, see below |
| Fault Detection | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | Physics + XGBoost, daily detectors | `test_incidents…`, `test_injection…`, browser | [page](screenshots/07-fault-detection.png) | No confirmed faults |
| Explainable AI | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | Every model type | `test_every_model_explains…`, browser | [page](screenshots/08-explainability.png) | Sampled for forests and support vectors |
| Financial Intelligence | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Energy only | n/a | `test_finance_by_hand`, `test_02_projection…`, browser | [page](screenshots/09-financial.png) | Prices are assumptions until entered |
| Degradation Analysis | IMPLEMENTED_AND_VERIFIED | yes | yes | n/a | Yes | Year on year, Theil–Sen, Huber | `test_degradation…`, browser | [page](screenshots/10-degradation.png) | No decline is shown |
| Predictive Maintenance | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | Integer program (HiGHS) | `test_optimizer…`, browser | [page](screenshots/11-maintenance.png) | Recovery values are the user's estimates |
| What-If Simulator | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Weather years | Physics, Monte Carlo | `test_03_…`, browser | [page](screenshots/12-simulator.png) | Downtime is whole-plant |
| Research Laboratory | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | 18 estimators | `test_06_…`, `test_07_…`, `test_08_…`, browser | [page](screenshots/13-research-lab.png) | Networks need the research profile |
| AI Copilot | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | Rules and text search | `test_11_…`, `test_copilot…`, browser | [page](screenshots/14-copilot.png) | Unusual wording may not be understood |
| Reports and Auditing | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | n/a | `test_every_report_kind…`, browser | [page](screenshots/15-reports.png) | 16 types |
| Data and Integrations | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Original files | n/a | `test_dataset.py`, `test_11_provider…`, browser | [page](screenshots/16-integrations.png) |  |

## The 12 audit issues

Causes and corrections: [REMEDIATION_TRACKER.md](REMEDIATION_TRACKER.md).

| # | Issue | Status | Tests in `test_audit.py` |
|---|---|---|---|
| 1 | Every model can be activated | IMPLEMENTED_AND_VERIFIED | `test_01_…` (3), browser |
| 2 | Energy compared on the same hours | IMPLEMENTED_AND_VERIFIED | `test_02_…` (5) |
| 3 | Downtime totals agree | IMPLEMENTED_AND_VERIFIED | `test_03_…` (3), browser |
| 4 | Mean and interval from the same losses | IMPLEMENTED_AND_VERIFIED | `test_04_…` (3) |
| 5 | Calendar blocks and partial days | IMPLEMENTED_AND_VERIFIED | `test_05_…` (3) |
| 6 | Quality filter against the experiment | IMPLEMENTED_AND_VERIFIED | `test_06_…` (3) |
| 7 | Origin of results | IMPLEMENTED_AND_VERIFIED | `test_07_…` (3) |
| 8 | Queued training is frozen | IMPLEMENTED_AND_VERIFIED | `test_08_…` (2) |
| 9 | Parallel tests | IMPLEMENTED_AND_VERIFIED | `test_09_…`, and full runs with 0, 2 and 12 workers |
| 10 | Plant, source and dates in the address | IMPLEMENTED_AND_VERIFIED | Browser: links, wrong link |
| 11 | Copilot and provider scope | IMPLEMENTED_AND_VERIFIED | `test_11_…` (5) |
| 12 | Forecast boundaries | IMPLEMENTED_AND_VERIFIED | `test_12_…` (6) |

## AI and research methods

| Feature | Status | Frontend | Backend | Database | Real data | Model | Tests | Evidence | Remaining limits |
|---|---|---|---|---|---|---|---|---|---|
| Linear, ridge, elastic net, support vectors | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | as named | `test_01_…` | Experiment 3 | Weak without physics |
| Random forest, extra trees | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | as named | `test_01_…` | Experiment 3 |  |
| XGBoost, histogram boosting | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | as named | `test_01_…` | Experiment 3 |  |
| LightGBM, CatBoost | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | as named | `test_01_…` | Experiment 3 | Research profile |
| Residual (physics + learning) models | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | 5 variants | `test_01_…` | Experiments 3, 6 |  |
| Physics-regularized network | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | 2 × 64 network | `test_every_model…` | Experiment 24 | Not a PINN; only one of four penalties helps |
| LSTM, GRU, temporal convolution, transformer | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | file | Yes | as named | `test_sequence_networks…` | Experiments 13, 19 | Research only: cannot be activated |
| Temporal Fusion Transformer | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | file | Yes | width 16 | `test_sequence_networks…` | Experiments 13, 19 | Research only; not better than simple methods below 7 days |
| Self-supervised pretraining | FAILED_VALIDATION | Research Laboratory | yes | file | Yes | masked network | `test_self_supervised…` | Experiment 20 | Runs correctly but does not help |
| Combining models | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | file | Yes | 5 methods | n/a | Experiment 25 | Stacking helps only with ground sensors |
| Combining NASA and NSRDB | FAILED_VALIDATION | Research Laboratory | yes | file | Yes | 3 methods | n/a | Experiment 17 | Worse than NSRDB alone |
| Conformal and other ranges | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | 7 methods | `test_dataset.py` | Experiments 10, 26, 39 | Coverage is measured, not guaranteed |
| Daily shortfall and CUSUM detectors | IMPLEMENTED_AND_VERIFIED | yes | yes | file | Artificial faults | estimates + CUSUM | `test_monitors…` | Experiments 8, 21 | 11% false alarms in 30 days for CUSUM |
| Autoencoders, one-class SVM, PCA, outlier factor | FAILED_VALIDATION | Research Laboratory | yes | file | Artificial faults | as named | n/a | Experiments 8, 21 | Miss steady losses |
| Sensor fault or lost generation | PARTIALLY_IMPLEMENTED | Research Laboratory | yes | file | Artificial faults | two rules | `test_sensor_or_plant` | Experiment 23 | Finds a stuck sensor, not one that reads 20% low |
| Drift and retraining policies | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | file | Yes | ADWIN, CUSUM, PSI | `test_monitors…` | Experiments 14, 29 | Models are never replaced automatically |
| Search for settings (Optuna) | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | yes | Yes | TPE, pruning | `test_platform.py` | New experiment → tuning | The 200-trial profile was not run |
| Several plants, transfer | IMPLEMENTED_AND_VERIFIED | Research Laboratory | yes | file | 2107 and 9068 | residual models | `test_second_plant…` | Experiments 30, 31 | Two plants only |
| Federated learning | PARTIALLY_IMPLEMENTED | Research Laboratory | yes | file | 2107 and 9068 | averaged network | n/a | Experiment 32 | Exchange simulated on one computer; no privacy test |
| Inverter graph network | PARTIALLY_IMPLEMENTED | Research Laboratory | yes | file | 9068, 8 modules | message passing | n/a | Experiment 33 | Graph inferred; real wiring is not published |
| Effect of cleaning or repairs | BLOCKED_BY_DATA | Research Laboratory | yes | n/a | No dated records | before and after with control | `test_before_and_after` | Experiment 34 | Placebo test only |
| Equipment lifetime | BLOCKED_BY_DATA | Research Laboratory | yes | n/a | No failure records | Kaplan–Meier, Weibull, Cox | `test_lifetime…` | Experiment 35 | Checked on generated times |
| Accuracy on real faults | BLOCKED_BY_DATA | yes | yes | yes | No labels | n/a | n/a | Fault Detection page | Grows when people confirm incidents |
| Accuracy of issued forecasts | BLOCKED_BY_DATA | yes | yes | yes | No meter data after the forecast | n/a | n/a | Energy Forecasting page | Scored when readings arrive |
| Experiment records, statuses, repetition | IMPLEMENTED_AND_VERIFIED | yes | yes | file | Yes | n/a | `test_07_…` | `data/research/` | Small differences on other computers |
| Model register and rollback | IMPLEMENTED_AND_VERIFIED | yes | yes | yes | Yes | n/a | `test_registry_rollback…` | Model registry |  |

## Operation

| Feature | Status | Evidence | Remaining limits |
|---|---|---|---|
| Work offline | IMPLEMENTED_AND_VERIFIED | Browser tests refuse outside calls; `--offline` | |
| Upgrade of an existing database | IMPLEMENTED_AND_VERIFIED | `test_database_of_the_earlier_version…`, and a copy of the real one | |
| `start-demo.ps1` | IMPLEMENTED_AND_VERIFIED | Run on this laptop | |
| `start-demo.sh`, macOS, Linux | BLOCKED_BY_ENVIRONMENT | Written | No such computer here |
| Docker with proxy certificate | BLOCKED_BY_ENVIRONMENT | `docker/certs/README.md` | Docker is not installed here |
| GitHub checks | IMPLEMENTED_NOT_EXECUTED | `.github/workflows/` | Run after the first push |
| Roles with tokens | IMPLEMENTED_AND_VERIFIED | `test_roles…` | No accounts or passwords |
| Local language model for wording | IMPLEMENTED_NOT_EXECUTED | Off by default | Never tested with a real model |
| PostgreSQL | NOT_IMPLEMENTED | | SQLite is enough for one user |
| Several users at once, load test | NOT_IMPLEMENTED | | |
