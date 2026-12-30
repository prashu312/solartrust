# Research protocol, frozen before scoring the test periods

Written on 26 December 2026, after comparing models on the **validation** period (January to June 2021) and before computing any hourly result on 2022 or 2023.

| Decision | Value | Reason |
|---|---|---|
| Training | January 2019 to December 2020 | Two full years of seasons |
| Validation | January to June 2021 | Model comparison and early stopping only |
| Calibration | July to December 2021 | Prediction ranges and alarm thresholds only |
| Retrospective test | January to December 2022 | **Not fully independent:** an earlier SolarTrust version inspected 2022 at half-hour resolution |
| Unseen test | January to October 2023 | Not opened for any modelling before this point |
| Hours compared | Daylight hours in which the meter and all three sources are complete | Same hours for every model |
| Primary metric | Mean absolute error, kW | Easy to interpret; hourly percentages explode near zero |
| Representative models | Ground: physics + random forest residual. NASA and NSRDB: physics-regularized network | Lowest or near-lowest validation error |
| Application models | Physics + XGBoost residual for all three sources | Exact explanations and no PyTorch needed; slightly less accurate on validation |
| Satellite substitution margin | 2% of the 706 kW AC limit = 14.12 kW extra error | An engineering choice: small against typical plant-level losses of 10% or more. **Set after seeing validation results, before seeing test results** |
| Decision rule | Satellite is "good enough" if the upper end of the 95% interval for extra error is below the margin | Moving-block bootstrap, 7-day blocks, 2,000 resamples |

Validation results already seen when this was written (mean absolute error, kW):

| | Physics | Best model |
|---|---|---|
| Ground sensors | 39.0 | 30.7 |
| NASA POWER | 53.7 | 43.5 |
| NSRDB | 46.9 | 37.4 |

No rule above may change after the test results are known. If something must change, the change and its reason are recorded here.

## Changes after freezing

- **Forecasting benchmark (experiment 13), 26 December 2026.** A first run was discarded because of two design errors. Persistence used the last hour even at night, which scored it on zeros. The networks had to learn day and night from scratch. Persistence now uses the last daylight reading, and the networks predict a share of cloudless output. Test scores of the first run had been seen. No other experiment was changed.
- **Fault injection (experiment 8), 26 December 2026.** The first run left out short winter days, because an hour after sunset was treated as a missing reading. Those hours now count as zero output and the experiment was repeated on all complete days.
