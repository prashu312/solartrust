# Experiment results

Written by `scripts/generate_research_figures.py` from the stored files in `data/research/`; do not edit by hand. The laboratory page and the CSV files use the same tables.

Errors are mean absolute errors (MAE) in kW unless stated. For models with randomness they are averaged over five random seeds, and the 95% intervals use the same averaged losses (paired bootstrap over 7-day calendar blocks, 2,000 resamples). Rules: [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md). Only the first question of experiment 39 is confirmatory; everything else is exploratory.

![Extra error against the margin](figures/substitution.svg)

![Error of the models](figures/models.svg)

![Artificial 30% losses found](figures/faults.svg)

![Forecast error by horizon](figures/forecast.svg)

## Main question

### E39: Blind test on 2024 and 2025

The confirmatory test of protocol 2 on 2024 and 2025. Models were trained on 2019 and 2020 and chosen before this data was opened.

**Confirmatory test on data opened after the protocol was fixed**

| System | Ground model, kW | Satellite model, kW | Extra error, kW (95% interval) | Within 14.12 kW |
|---|---|---|---|---|
| NSRDB (confirmatory) | 32.9 | 41.7 | +8.8 (+5.8 to +11.6) | Yes |
| NASA POWER | 32.9 | 53.2 | +20.2 (+15.2 to +25.7) | No |

8,440 matched hours in 24 months. Loss averaged over five random seeds; true 7-day calendar blocks.

**The same result calculated in other ways, NSRDB**

| Method | Extra error, kW (95% interval) |
|---|---|
| Expected over five seeds (primary) | +8.8 (+5.8 to +11.6) |
| Including variation between seeds | +8.8 (+5.8 to +11.7) |
| One seed | +8.6 (+5.7 to +11.4) |
| Average of five networks | +8.4 (+5.5 to +11.3) |
| Blocks of 3 days | +6.6 to +11.0 |
| Blocks of 7 days | +5.8 to +11.6 |
| Blocks of 14 days | +4.8 to +12.3 |
| Blocks of 28 days | +3.9 to +12.6 |

**Margins**

| Share of AC limit | Margin, kW | NSRDB within | NASA within |
|---|---|---|---|
| 0.5% | 3.53 | No | No |
| 1% | 7.06 | No | No |
| 2% | 14.12 | Yes | No |
| 3% | 21.18 | Yes | No |
| 5% | 35.30 | Yes | Yes |

2% was fixed in advance.

**By sampling interval of the site sensor**

| Period | Hours | System | Ground model, kW | Satellite model, kW | Extra error, kW (95% interval) | Within 14.12 kW |
|---|---|---|---|---|---|---|
| 5-minute sensor data (to 1 November 2024) | 3,721 | NSRDB | 26.3 | 32.8 | +6.5 (+2.8 to +9.9) | Yes |
| 5-minute sensor data (to 1 November 2024) | 3,721 | NASA POWER | 26.3 | 41.6 | +15.3 (+9.3 to +21.6) | No |
| 15-minute sensor data | 4,719 | NSRDB | 38.2 | 48.7 | +10.6 (+6.3 to +14.9) | No |
| 15-minute sensor data | 4,719 | NASA POWER | 38.2 | 62.3 | +24.1 (+16.1 to +33.2) | No |

**By completeness of the days**

| Cohort | Hours | System | Ground model, kW | Satellite model, kW | Extra error, kW (95% interval) | Within 14.12 kW |
|---|---|---|---|---|---|---|
| Without provider-filled samples | 7,156 | NSRDB | 35.8 | 44.1 | +8.3 (+5.2 to +11.4) | Yes |
| Without provider-filled samples | 7,156 | NASA POWER | 35.8 | 56.3 | +20.4 (+14.9 to +26.7) | No |
| Complete days only | 7,302 | NSRDB | 34.2 | 42.3 | +8.1 (+5.1 to +11.1) | Yes |
| Complete days only | 7,302 | NASA POWER | 34.2 | 53.4 | +19.2 (+13.8 to +25.1) | No |
| Days with at least 90% coverage | 8,336 | NSRDB | 33.0 | 41.8 | +8.8 (+5.9 to +11.6) | Yes |
| Days with at least 90% coverage | 8,336 | NASA POWER | 33.0 | 53.4 | +20.4 (+15.4 to +26.0) | No |
| Days with at least 80% coverage | 8,376 | NSRDB | 32.9 | 41.7 | +8.8 (+5.9 to +11.6) | Yes |
| Days with at least 80% coverage | 8,376 | NASA POWER | 32.9 | 53.3 | +20.3 (+15.3 to +25.8) | No |

**Daily energy, complete days only**

| Source | Mean absolute error, kWh |
|---|---|
| Ground sensors | 384 |
| NASA POWER | 510 |
| NSRDB | 413 |

593 complete days with 3,766 kWh on average.

**All models, Ground sensors**

| Model | MAE kW | Seed spread | RMSE | Bias | R² | Against physics, kW | Holm p |
|---|---|---|---|---|---|---|---|
| Extra trees | 32.4 | 0.02 | 46.9 | +2.3 | 0.957 | -10.8 (-12.7 to -8.4) | 0.008 |
| Random forest | 32.7 | 0.04 | 47.7 | +2.1 | 0.955 | -10.4 (-12.5 to -8.0) | 0.008 |
| Physics + random forest residual | 32.9 | 0.03 | 47.9 | +3.5 | 0.955 | -10.2 (-12.2 to -7.9) | 0.008 |
| Physics-regularized neural network | 33.2 | 0.22 | 47.6 | +8.1 | 0.956 | -9.9 (-11.3 to -8.3) | 0.008 |
| CatBoost | 33.3 | 0.06 | 47.9 | +1.8 | 0.955 | -9.8 (-12.0 to -7.3) | 0.008 |
| Physics + XGBoost residual | 33.5 | 0.03 | 47.9 | +2.8 | 0.955 | -9.7 (-11.8 to -7.3) | 0.008 |
| Physics + neural residual | 33.5 | 1.00 | 47.7 | +8.3 | 0.955 | -9.6 (-11.1 to -8.0) | 0.008 |
| Physics + LightGBM residual | 33.6 | 0.08 | 48.3 | +2.6 | 0.954 | -9.6 (-11.6 to -7.1) | 0.008 |
| Histogram gradient boosting | 33.9 | 0.00 | 48.9 | +1.3 | 0.953 | -9.2 (-11.5 to -6.6) | 0.008 |
| Neural network | 34.0 | 0.73 | 48.5 | +7.6 | 0.954 | -9.1 (-10.6 to -7.5) | 0.008 |
| XGBoost | 34.4 | 0.30 | 49.3 | +0.8 | 0.952 | -8.7 (-11.1 to -6.0) | 0.008 |
| LightGBM | 34.5 | 0.23 | 49.7 | +1.4 | 0.952 | -8.7 (-11.0 to -6.1) | 0.008 |
| Physics + ridge residual | 35.4 |  | 48.0 | +4.1 | 0.955 | -7.8 (-9.9 to -5.4) | 0.008 |
| Support vector regression | 36.7 |  | 52.4 | +3.0 | 0.946 | -6.4 (-8.5 to -4.1) | 0.008 |
| Linear regression | 38.2 |  | 50.0 | +2.5 | 0.951 | -4.9 (-7.5 to -2.2) | 0.008 |
| Ridge regression | 38.2 |  | 50.0 | +2.4 | 0.951 | -4.9 (-7.4 to -2.2) | 0.008 |
| Elastic net | 39.2 |  | 50.8 | +2.1 | 0.949 | -4.0 (-6.5 to -1.3) | 0.008 |
| Physics only | 43.2 |  | 61.4 | +21.5 | 0.926 |  |  |

Exploratory.

**All models, NASA POWER**

| Model | MAE kW | Seed spread | RMSE | Bias | R² | Against physics, kW | Holm p |
|---|---|---|---|---|---|---|---|
| Neural network | 52.7 | 0.50 | 77.7 | +7.1 | 0.881 | -10.1 (-13.0 to -7.0) | 0.008 |
| Physics-regularized neural network | 53.2 | 0.52 | 78.2 | +5.8 | 0.880 | -9.6 (-12.6 to -6.4) | 0.008 |
| Physics + neural residual | 53.2 | 0.42 | 78.0 | +6.0 | 0.881 | -9.5 (-12.6 to -6.2) | 0.008 |
| Support vector regression | 53.5 |  | 79.8 | +7.2 | 0.875 | -9.2 (-12.2 to -6.1) | 0.008 |
| Physics + random forest residual | 53.8 | 0.03 | 79.8 | +2.6 | 0.875 | -8.9 (-12.2 to -5.3) | 0.008 |
| Physics + XGBoost residual | 53.9 | 0.08 | 79.2 | +2.5 | 0.877 | -8.8 (-12.1 to -5.1) | 0.008 |
| Physics + ridge residual | 54.0 |  | 78.3 | +3.2 | 0.880 | -8.7 (-12.1 to -5.3) | 0.008 |
| Extra trees | 54.3 | 0.05 | 80.4 | +2.8 | 0.873 | -8.4 (-11.8 to -4.9) | 0.008 |
| Physics + LightGBM residual | 54.4 | 0.07 | 80.1 | +2.7 | 0.874 | -8.3 (-11.7 to -4.7) | 0.008 |
| Random forest | 54.4 | 0.07 | 80.9 | +2.6 | 0.872 | -8.3 (-11.7 to -4.8) | 0.008 |
| CatBoost | 54.9 | 0.08 | 80.5 | +2.3 | 0.873 | -7.8 (-11.3 to -4.3) | 0.008 |
| XGBoost | 55.5 | 0.14 | 81.5 | +2.7 | 0.870 | -7.3 (-10.8 to -3.6) | 0.008 |
| LightGBM | 56.6 | 0.11 | 83.3 | +2.8 | 0.864 | -6.1 (-9.7 to -2.4) | 0.008 |
| Histogram gradient boosting | 56.6 | 0.00 | 83.2 | +2.7 | 0.864 | -6.1 (-9.7 to -2.4) | 0.008 |
| Physics only | 62.7 |  | 89.4 | +32.6 | 0.843 |  |  |
| Ridge regression | 64.1 |  | 88.3 | +9.5 | 0.847 | +1.3 (-2.6 to +5.4) | 1.000 |
| Linear regression | 64.1 |  | 88.3 | +9.6 | 0.847 | +1.3 (-2.6 to +5.4) | 1.000 |
| Elastic net | 64.2 |  | 88.4 | +9.4 | 0.847 | +1.5 (-2.4 to +5.6) | 1.000 |

Exploratory.

**All models, NSRDB**

| Model | MAE kW | Seed spread | RMSE | Bias | R² | Against physics, kW | Holm p |
|---|---|---|---|---|---|---|---|
| Physics-regularized neural network | 41.7 | 1.11 | 59.7 | +10.1 | 0.930 | -13.1 (-16.0 to -9.7) | 0.008 |
| Neural network | 41.9 | 0.58 | 59.9 | +7.7 | 0.930 | -12.8 (-15.9 to -9.4) | 0.008 |
| Physics + neural residual | 42.6 | 0.72 | 60.2 | +7.7 | 0.929 | -12.2 (-15.3 to -8.7) | 0.008 |
| Physics + XGBoost residual | 42.6 | 0.02 | 60.5 | +3.9 | 0.928 | -12.1 (-15.7 to -8.2) | 0.008 |
| Physics + random forest residual | 42.6 | 0.05 | 60.8 | +3.6 | 0.928 | -12.1 (-15.7 to -8.2) | 0.008 |
| Physics + LightGBM residual | 42.7 | 0.07 | 60.9 | +3.9 | 0.927 | -12.0 (-15.6 to -8.0) | 0.008 |
| Physics + ridge residual | 42.9 |  | 60.3 | +4.2 | 0.929 | -11.9 (-15.5 to -7.9) | 0.008 |
| CatBoost | 42.9 | 0.09 | 61.0 | +3.9 | 0.927 | -11.9 (-15.4 to -7.8) | 0.008 |
| Extra trees | 43.0 | 0.05 | 61.3 | +3.5 | 0.926 | -11.8 (-15.4 to -7.8) | 0.008 |
| Random forest | 43.1 | 0.05 | 61.6 | +3.1 | 0.926 | -11.6 (-15.2 to -7.6) | 0.008 |
| Support vector regression | 43.4 |  | 61.6 | +4.7 | 0.926 | -11.4 (-14.8 to -7.5) | 0.008 |
| XGBoost | 43.5 | 0.09 | 62.0 | +3.8 | 0.925 | -11.2 (-14.8 to -7.1) | 0.008 |
| LightGBM | 43.7 | 0.13 | 62.3 | +3.7 | 0.924 | -11.1 (-14.7 to -7.0) | 0.008 |
| Histogram gradient boosting | 44.1 | 0.00 | 62.7 | +3.8 | 0.923 | -10.7 (-14.3 to -6.5) | 0.008 |
| Linear regression | 51.5 |  | 69.4 | +11.6 | 0.905 | -3.3 (-7.4 to +1.0) | 0.445 |
| Ridge regression | 51.5 |  | 69.5 | +11.6 | 0.905 | -3.2 (-7.4 to +1.1) | 0.445 |
| Elastic net | 52.2 |  | 70.0 | +12.0 | 0.904 | -2.6 (-6.7 to +1.7) | 0.445 |
| Physics only | 54.8 |  | 76.3 | +43.4 | 0.886 |  |  |

Exploratory.

**Did the ranges hold?**

| Source | 80% aim | 90% aim | 95% aim |
|---|---|---|---|
| Ground sensors | 81.5% | 88.7% | 93.7% |
| NASA POWER | 79.8% | 89.2% | 94.4% |
| NSRDB | 82.6% | 91.4% | 95.3% |

Calibrated in 2021, three to four years earlier.

**Error by sky**

| Sky | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| clear | 6,047 | 38.8 | 44.8 | 40.6 |
| cloudy | 902 | 9.6 | 82.2 | 33.6 |
| partly cloudy | 1,491 | 23.3 | 69.7 | 51.1 |

*Run 20261230T113436Z-90d5050a, commit 8bed356f, current.*

### E05: Can a satellite replace the sensor?

Is the satellite-only system within a preset margin of the ground-sensor system?

**Extra error of a satellite-only system**

| Satellite | Year | Ground model, kW | Satellite model, kW | Extra error, kW (95% interval) | Within 14.12 kW | One-sided 95% limit | One seed | Average of five models |
|---|---|---|---|---|---|---|---|---|
| NSRDB | 2022 | 36.4 | 45.7 | +9.3 (+6.1 to +12.4) | Yes | 11.8 | +8.6 (+5.4 to +11.5) | +9.1 (+5.9 to +12.1) |
| NSRDB | 2023 | 35.1 | 43.3 | +8.3 (+5.4 to +11.1) | Yes | 10.5 | +8.5 (+5.6 to +11.3) | +7.9 (+5.1 to +10.8) |
| NASA POWER | 2022 | 36.4 | 53.8 | +17.4 (+12.8 to +21.9) | No | 21.0 | +17.4 (+12.7 to +22.2) | +17.2 (+12.6 to +21.6) |
| NASA POWER | 2023 | 35.1 | 56.0 | +20.9 (+16.6 to +25.5) | No | 24.7 | +22.1 (+17.5 to +26.9) | +20.6 (+16.3 to +25.2) |

Models: Ground sensors: Physics + random forest residual, NASA POWER: Physics-regularized neural network, NSRDB: Physics-regularized neural network. Primary value: expected over five random seeds.

**Daily energy on complete days**

| Satellite | Year | Ground model error, kWh | Satellite model error, kWh | Days |
|---|---|---|---|---|
| NSRDB | 2022 | 401 | 462 | 234 |
| NSRDB | 2023 | 456 | 462 | 209 |
| NASA POWER | 2022 | 401 | 507 | 234 |
| NASA POWER | 2023 | 456 | 566 | 209 |

**Availability**

|  | Ground sensor | Satellites |
|---|---|---|
| Daylight hours with a meter reading | 95.8% | 100.0% |
| In suspected downtime (265 hours) | 41.1% | 100.0% |

*Run 20261230T113518Z-e711eabb, commit 8bed356f, reproduced.*

### E36: How the margin decides

How the substitution verdict depends on the margin. 2% stays primary whatever this shows.

**Verdict by margin**

| System | Year | Extra error, kW | 0.5% | 1% | 2% (primary) | 3% | 5% | Smallest margin passed |
|---|---|---|---|---|---|---|---|---|
| NSRDB | 2022 | +9.3 (+6.1 to +12.4) | No | No | Yes | Yes | Yes | 12.4 kW (1.7%) |
| NSRDB | 2023 | +8.3 (+5.4 to +11.1) | No | No | Yes | Yes | Yes | 11.1 kW (1.6%) |
| NASA POWER | 2022 | +17.4 (+12.8 to +21.9) | No | No | No | No | Yes | 21.9 kW (3.1%) |
| NASA POWER | 2023 | +20.9 (+16.6 to +25.5) | No | No | No | No | Yes | 25.5 kW (3.6%) |

The 14.12 kW margin is 4.3% of mean daylight output. The margin is an engineering choice. It should follow from the loss that must be noticed, not from this table.

*Run 20261230T113521Z-5fbb360e, commit 8bed356f, current.*

### E16: Complete against partial days

Does the answer change when days are complete, or nearly complete? And are incomplete days different days?

**The main question in each cohort**

| Cohort | Year | Hours | Days | System | Ground model, kW | Satellite model, kW | Extra error, kW (95% interval) | Within 14.12 kW |
|---|---|---|---|---|---|---|---|---|
| All matched daylight hours | 2022 | 3,977 | 337 | NSRDB | 36.4 | 45.7 | +9.3 (+6.1 to +12.4) | Yes |
| All matched daylight hours | 2022 | 3,977 | 337 | NASA POWER | 36.4 | 53.8 | +17.4 (+12.8 to +21.9) | No |
| All matched daylight hours | 2023 | 3,714 | 303 | NSRDB | 35.1 | 43.3 | +8.3 (+5.4 to +11.1) | Yes |
| All matched daylight hours | 2023 | 3,714 | 303 | NASA POWER | 35.1 | 56.0 | +20.9 (+16.6 to +25.5) | No |
| Without provider-filled samples | 2022 | 2,596 | 319 | NSRDB | 38.0 | 44.6 | +6.6 (+3.3 to +9.9) | Yes |
| Without provider-filled samples | 2022 | 2,596 | 319 | NASA POWER | 38.0 | 52.4 | +14.4 (+8.7 to +19.7) | No |
| Without provider-filled samples | 2023 | 3,244 | 303 | NSRDB | 37.2 | 45.7 | +8.5 (+5.4 to +11.6) | Yes |
| Without provider-filled samples | 2023 | 3,244 | 303 | NASA POWER | 37.2 | 59.1 | +21.9 (+16.9 to +27.3) | No |
| Complete days only | 2022 | 2,884 | 234 | NSRDB | 35.9 | 45.7 | +9.8 (+6.3 to +13.3) | Yes |
| Complete days only | 2022 | 2,884 | 234 | NASA POWER | 35.9 | 51.6 | +15.7 (+10.9 to +20.5) | No |
| Complete days only | 2023 | 2,692 | 209 | NSRDB | 38.9 | 44.1 | +5.2 (+2.5 to +7.7) | Yes |
| Complete days only | 2023 | 2,692 | 209 | NASA POWER | 38.9 | 55.1 | +16.2 (+11.8 to +20.9) | No |
| Days with at least 90% coverage | 2022 | 3,880 | 326 | NSRDB | 36.1 | 45.5 | +9.4 (+6.2 to +12.5) | Yes |
| Days with at least 90% coverage | 2022 | 3,880 | 326 | NASA POWER | 36.1 | 53.7 | +17.6 (+12.9 to +22.2) | No |
| Days with at least 90% coverage | 2023 | 3,676 | 299 | NSRDB | 35.1 | 42.9 | +7.8 (+5.2 to +10.3) | Yes |
| Days with at least 90% coverage | 2023 | 3,676 | 299 | NASA POWER | 35.1 | 55.9 | +20.8 (+16.5 to +25.4) | No |
| Days with at least 80% coverage | 2022 | 3,931 | 331 | NSRDB | 36.1 | 45.4 | +9.3 (+6.1 to +12.4) | Yes |
| Days with at least 80% coverage | 2022 | 3,931 | 331 | NASA POWER | 36.1 | 53.5 | +17.4 (+12.7 to +21.9) | No |
| Days with at least 80% coverage | 2023 | 3,706 | 302 | NSRDB | 35.0 | 43.4 | +8.3 (+5.5 to +11.1) | Yes |
| Days with at least 80% coverage | 2023 | 3,706 | 302 | NASA POWER | 35.0 | 56.0 | +21.0 (+16.6 to +25.6) | No |

**Calendar coverage**

| Year | Days | Complete | Partial | No common hour | Daylight hours | Matched | Coverage |
|---|---|---|---|---|---|---|---|
| 2022 | 365 | 234 | 103 | 28 | 4,441 | 3,977 | 89.6% |
| 2023 | 304 | 209 | 94 | 1 | 3,830 | 3,714 | 97.0% |

**Are incomplete days different?**

| Year | Quantity | Complete days | Incomplete days | Standardized difference |
|---|---|---|---|---|
| 2022 | Sunlight, W/m² | 528.43 | 481.04 | -0.36 |
| 2022 | Share of cloudless | 0.92 | 0.85 | -0.38 |
| 2022 | Temperature, °C | 22.43 | 19.68 | -0.31 |
| 2022 | Output, kW | 334.39 | 261.87 | -0.64 |
| 2023 | Sunlight, W/m² | 536.29 | 421.58 | -0.79 |
| 2023 | Share of cloudless | 0.91 | 0.77 | -0.70 |
| 2023 | Temperature, °C | 22.19 | 18.39 | -0.42 |
| 2023 | Output, kW | 338.99 | 278.57 | -0.58 |

A standardized difference beyond about 0.2 means that incomplete days are not like complete ones, so missing data cannot be treated as random.

*Run 20261230T113523Z-7b5256d3, commit 8bed356f, current.*

### E15: Does the outage rule favour a source?

Does the rule that removes suspected outages from training favour one source? Test hours are the same for every rule.

**Results under each cleaning rule**

| Rule | What it does | Training hours removed | Year | Same model: ground | NASA | NSRDB | NSRDB extra error, kW | Within margin | NASA extra error, kW | Within margin |
|---|---|---|---|---|---|---|---|---|---|---|
| neutral | Meter near zero with the sun over 15 degrees; no weather source | 43 | 2022 | 37.7 | 54.2 | 45.3 | +9.3 (+6.1 to +12.4) | Yes | +17.4 (+12.8 to +21.9) | No |
| neutral | Meter near zero with the sun over 15 degrees; no weather source | 43 | 2023 | 36.6 | 57.3 | 45.7 | +8.3 (+5.4 to +11.1) | Yes | +20.9 (+16.6 to +25.5) | No |
| legacy | Protocol 1: judged with NSRDB | 97 | 2022 | 37.6 | 54.1 | 45.1 | +9.0 (+5.8 to +12.1) | Yes | +17.4 (+12.7 to +21.9) | No |
| legacy | Protocol 1: judged with NSRDB | 97 | 2023 | 36.3 | 57.1 | 45.6 | +8.4 (+5.5 to +11.2) | Yes | +20.4 (+16.1 to +25.1) | No |
| consensus | Two of three sources disagree with the meter | 91 | 2022 | 37.5 | 54.1 | 45.1 | +8.4 (+5.1 to +11.3) | Yes | +17.4 (+12.7 to +21.9) | No |
| consensus | Two of three sources disagree with the meter | 91 | 2023 | 36.2 | 57.1 | 45.4 | +7.5 (+4.6 to +10.3) | Yes | +20.9 (+16.4 to +25.6) | No |
| none | Nothing removed | 0 | 2022 | 38.0 | 54.6 | 45.6 | +8.3 (+5.3 to +11.2) | Yes | +17.4 (+12.7 to +21.9) | No |
| none | Nothing removed | 0 | 2023 | 38.9 | 59.7 | 47.9 | +6.8 (+4.0 to +9.7) | Yes | +19.6 (+15.3 to +24.0) | No |

All test hours, including suspected downtime, are scored under every rule.

*Run 20261230T115544Z-13a7ea1a, commit c0fd893f, current.*

## Weather sources

### E01: Irradiance of each source

Plane-of-array irradiance from NASA and NSRDB against the ground sensor (W/m2).

**Irradiance on the panels against the ground sensor**

| Source | Hours | MAE W/m² | RMSE | Bias | Correlation |
|---|---|---|---|---|---|
| NASA POWER | 20,474 | 65.8 | 99.9 | +24.5 | 0.957 |
| NSRDB | 20,474 | 57.1 | 80.4 | +38.2 | 0.978 |

NASA minus NSRDB: +8.7 (+6.4 to +11.1) W/m². Horizontal NASA and NSRDB values were converted to the 25 degree plane first. The ground sensor has no published calibration record, so differences are not all satellite error.

**By year**

| Year | NASA MAE | NSRDB MAE |
|---|---|---|
| 2019 | 64.8 | 53.4 |
| 2020 | 71.4 | 59.5 |
| 2021 | 68.3 | 61.3 |
| 2022 | 61.0 | 53.9 |
| 2023 | 62.7 | 57.6 |

*Run 20261230T113437Z-39f9c649, commit 8bed356f, current.*

### E02: Physics only, by source

Irradiance source and meteorology source separated (A-E), then model-choice sensitivity.

**Physics only**

| Pipeline | Irradiance | Weather | MAE 2022 | MAE 2023 | Bias 2023 |
|---|---|---|---|---|---|
| A | Ground sensors | Ground sensors | 44.9 | 41.5 | +11.5 |
| B | NASA POWER | Ground sensors | 62.4 | 58.4 | +26.1 |
| C | NSRDB | Ground sensors | 56.4 | 52.2 | +40.3 |
| D | NASA POWER | NASA POWER | 61.0 | 56.2 | +22.5 |
| E | NSRDB | NSRDB | 55.2 | 49.1 | +36.1 |

**Model choices, validation MAE**

| Choice | NASA | NSRDB |
|---|---|---|
| isotropic | 55.1 | 47.9 |
| haydavies | 54.6 | 47.6 |
| perez | 56.4 | 49.6 |

Sky model for tilting. Hay-Davies is used.

*Run 20261230T113438Z-7292044f, commit 8bed356f, current.*

### E07: Provider-filled samples

Do provider-filled NSRDB samples hurt? Needs flagged and unflagged hours, so a strict-quality filter cannot be combined with it.

**2022**

| Hours | Count | Trained on all | Trained without filled | Ground model, same hours |
|---|---|---|---|---|
| unflagged | 2,596 | 43.3 | 42.5 | 39.5 |
| flagged | 1,381 | 49.0 | 52.3 | 34.1 |
| all | 3,977 | 45.3 | 45.9 | 37.7 |

Flagged hours are also cloudier or lower-sun hours, so their higher error is not all caused by filling. The ground model on the same hours shows how much is due to the hours themselves.

**2023**

| Hours | Count | Trained on all | Trained without filled | Ground model, same hours |
|---|---|---|---|---|
| unflagged | 3,244 | 48.0 | 48.5 | 38.7 |
| flagged | 470 | 29.4 | 34.9 | 22.4 |
| all | 3,714 | 45.7 | 46.8 | 36.6 |

Flagged hours are also cloudier or lower-sun hours, so their higher error is not all caused by filling. The ground model on the same hours shows how much is due to the hours themselves.

*Run 20261230T113536Z-4e92d155, commit c0fd893f, current.*

### E17: Both satellites together

NASA and NSRDB together against each alone. Weights come from validation data only. No ground weather is used.

**2022**

| Input | MAE kW | Against NSRDB alone, kW | Extra error over ground, kW | Within 14.12 kW |
|---|---|---|---|---|
| NASA POWER alone | 53.8 | +8.1 (+5.3 to +11.3) | +17.4 (+12.8 to +21.9) | No |
| NSRDB alone | 45.7 | reference | +9.3 (+6.1 to +12.4) | Yes |
| Simple average | 48.2 | +2.4 (+1.1 to +4.0) | +11.8 (+8.3 to +15.0) | No |
| Validation-weighted average | 47.6 | +1.8 (+0.7 to +3.2) | +11.2 (+7.7 to +14.2) | No |
| One model with both inputs | 45.2 | -0.5 (-2.1 to +1.1) | +8.8 (+6.2 to +11.2) | Yes |

Weight of NSRDB from validation: 0.58. Both satellite products use MERRA-2 weather, so only their irradiance is independent.

**2023**

| Input | MAE kW | Against NSRDB alone, kW | Extra error over ground, kW | Within 14.12 kW |
|---|---|---|---|---|
| NASA POWER alone | 56.0 | +12.7 (+9.5 to +16.1) | +20.9 (+16.6 to +25.5) | No |
| NSRDB alone | 43.3 | reference | +8.3 (+5.4 to +11.1) | Yes |
| Simple average | 47.6 | +4.2 (+2.8 to +5.7) | +12.5 (+9.3 to +15.8) | No |
| Validation-weighted average | 46.6 | +3.3 (+2.1 to +4.5) | +11.5 (+8.4 to +14.7) | No |
| One model with both inputs | 45.7 | +2.3 (-0.0 to +5.0) | +10.6 (+7.6 to +13.6) | Yes |

Weight of NSRDB from validation: 0.58. Both satellite products use MERRA-2 weather, so only their irradiance is independent.

*Run 20261230T113527Z-81189c5e, commit c0fd893f, current.*

### E09: Error by weather and season

Mean over seeds within weather and season groups.

**By sky, 2022**

| Sky | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| clear | 3,002 | 38.9 | 46.9 | 42.8 |
| cloudy | 283 | 20.6 | 90.6 | 43.0 |
| partly cloudy | 692 | 32.0 | 68.8 | 59.5 |

**By season, 2022**

| Season | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| Autumn | 948 | 35.4 | 57.3 | 46.8 |
| Spring | 1,103 | 39.5 | 57.1 | 44.3 |
| Summer | 1,154 | 43.1 | 50.9 | 48.4 |
| Winter | 772 | 23.1 | 49.3 | 42.4 |

**By irradiance, 2022**

| Irradiance | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| 0-200 W/m2 | 1,098 | 17.9 | 35.9 | 28.1 |
| 200-500 W/m2 | 933 | 39.7 | 64.8 | 54.2 |
| 500-800 W/m2 | 908 | 42.2 | 62.1 | 54.0 |
| over 800 W/m2 | 1,038 | 47.9 | 55.7 | 49.5 |

**By temperature, 2022**

| Temperature | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| 10-20 C | 1,278 | 31.5 | 54.7 | 44.1 |
| 20-30 C | 1,339 | 38.4 | 56.3 | 44.5 |
| over 30 C | 999 | 47.8 | 52.7 | 51.5 |
| under 10 C | 361 | 14.8 | 44.9 | 40.0 |

**By sky, 2023**

| Sky | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| clear | 2,688 | 38.5 | 51.4 | 41.1 |
| cloudy | 350 | 14.2 | 69.6 | 34.2 |
| partly cloudy | 676 | 32.3 | 67.2 | 56.9 |

**By season, 2023**

| Season | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| Autumn | 694 | 19.4 | 44.1 | 28.1 |
| Spring | 1,160 | 36.7 | 60.6 | 44.2 |
| Summer | 1,277 | 43.9 | 58.5 | 52.8 |
| Winter | 583 | 31.0 | 55.4 | 38.9 |

**By irradiance, 2023**

| Irradiance | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| 0-200 W/m2 | 1,102 | 14.4 | 31.5 | 24.3 |
| 200-500 W/m2 | 907 | 36.8 | 68.5 | 50.1 |
| 500-800 W/m2 | 738 | 44.1 | 63.1 | 50.9 |
| over 800 W/m2 | 967 | 50.1 | 66.8 | 52.8 |

**By temperature, 2023**

| Temperature | Hours | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| 10-20 C | 1,300 | 33.1 | 60.0 | 42.3 |
| 20-30 C | 1,544 | 36.7 | 51.8 | 43.3 |
| over 30 C | 525 | 43.5 | 58.7 | 50.5 |
| under 10 C | 345 | 22.3 | 55.2 | 36.4 |

*Run 20261230T113527Z-08abfeea, commit c0fd893f, current.*

## Models

### E03: All models on all sources

Every model on identical hours for each source. Means, intervals and rankings all use the same per-hour loss averaged over the seeds.

**Ground sensors**

| Model | Family | Validation MAE | 2022 MAE | 2023 MAE | Seed spread 2023 | One seed 2023 | Average of seeds 2023 | RMSE 2023 | Bias 2023 | R² 2023 | Against physics 2023, kW | Holm p | Outside limits before clipping |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Physics + random forest residual | Hybrid residual | 30.7 | 36.4 | 35.1 | 0.03 | 35.0 | 35.0 | 50.9 | -5.0 | 0.951 | -6.4 (-9.2 to -3.4) | 0.008 | 0.1% |
| Extra trees | Direct | 31.2 | 37.2 | 35.6 | 0.04 | 35.5 | 35.6 | 51.7 | -5.2 | 0.949 | -5.9 (-8.7 to -2.8) | 0.008 | 0.0% |
| Random forest | Direct | 31.4 | 37.1 | 36.1 | 0.05 | 36.1 | 36.1 | 52.3 | -5.6 | 0.948 | -5.4 (-8.3 to -2.2) | 0.019 | 0.0% |
| Physics-regularized neural network | Physics-regularized | 30.6 | 37.9 | 36.6 | 0.53 | 36.7 | 36.2 | 52.6 | -3.5 | 0.948 | -4.9 (-7.3 to -2.4) | 0.008 | 1.6% |
| Physics + XGBoost residual | Hybrid residual | 31.3 | 37.7 | 36.6 | 0.07 | 36.6 | 36.6 | 51.6 | -6.1 | 0.950 | -4.9 (-7.9 to -1.6) | 0.049 | 1.5% |
| Physics + LightGBM residual | Hybrid residual | 31.4 | 37.5 | 36.6 | 0.06 | 36.6 | 36.6 | 51.9 | -6.1 | 0.949 | -4.9 (-7.9 to -1.5) | 0.049 | 1.5% |
| Physics + neural residual | Hybrid residual | 30.3 | 37.3 | 36.7 | 0.41 | 37.1 | 36.3 | 52.5 | -3.4 | 0.948 | -4.8 (-7.2 to -2.2) | 0.008 | 2.1% |
| Histogram gradient boosting | Direct | 32.0 | 38.4 | 37.3 | 0.00 | 37.3 | 37.3 | 53.4 | -5.5 | 0.946 | -4.2 (-7.3 to -0.8) | 0.112 | 0.9% |
| Neural network | Direct | 30.9 | 38.5 | 37.4 | 0.54 | 37.5 | 37.1 | 53.4 | -4.1 | 0.946 | -4.1 (-6.5 to -1.5) | 0.024 | 2.9% |
| CatBoost | Direct | 31.7 | 38.5 | 37.5 | 0.08 | 37.4 | 37.4 | 52.9 | -6.0 | 0.947 | -4.0 (-7.1 to -0.5) | 0.160 | 0.6% |
| Support vector regression | Direct | 32.5 | 40.6 | 37.9 |  | 37.9 |  | 53.7 | -7.0 | 0.945 | -3.6 (-7.0 to +0.0) | 0.301 | 2.9% |
| XGBoost | Direct | 32.1 | 38.6 | 38.2 | 0.24 | 38.3 | 38.1 | 54.1 | -6.7 | 0.945 | -3.3 (-6.6 to +0.5) | 0.417 | 0.7% |
| LightGBM | Direct | 32.3 | 38.4 | 38.2 | 0.29 | 38.6 | 38.1 | 54.6 | -5.8 | 0.943 | -3.3 (-6.5 to +0.4) | 0.417 | 0.7% |
| Physics + ridge residual | Hybrid residual | 34.4 | 43.0 | 40.6 |  | 40.6 |  | 55.6 | -6.6 | 0.941 | -0.8 (-3.7 to +2.0) | 0.840 | 6.4% |
| Physics only | Physics only | 39.1 | 44.9 | 41.5 |  | 41.5 |  | 61.4 | +11.5 | 0.929 | reference |  | 0.0% |
| Ridge regression | Direct | 38.0 | 45.5 | 43.5 |  | 43.5 |  | 58.5 | -7.2 | 0.935 | +2.0 (-1.2 to +5.5) | 0.840 | 6.0% |
| Linear regression | Direct | 38.0 | 45.5 | 43.5 |  | 43.5 |  | 58.5 | -7.2 | 0.935 | +2.0 (-1.2 to +5.5) | 0.840 | 6.0% |
| Elastic net | Direct | 38.6 | 46.6 | 43.7 |  | 43.7 |  | 59.0 | -7.5 | 0.934 | +2.2 (-1.1 to +5.8) | 0.840 | 5.7% |

**NASA POWER**

| Model | Family | Validation MAE | 2022 MAE | 2023 MAE | Seed spread 2023 | One seed 2023 | Average of seeds 2023 | RMSE 2023 | Bias 2023 | R² 2023 | Against physics 2023, kW | Holm p | Outside limits before clipping |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Extra trees | Direct | 46.7 | 55.0 | 55.5 | 0.02 | 55.5 | 55.4 | 75.9 | -9.6 | 0.891 | -0.7 (-6.5 to +4.9) | 1.000 | 0.0% |
| Physics + random forest residual | Hybrid residual | 46.4 | 54.3 | 55.7 | 0.05 | 55.7 | 55.6 | 76.5 | -10.2 | 0.889 | -0.5 (-6.4 to +5.3) | 1.000 | 0.0% |
| Neural network | Direct | 43.5 | 54.6 | 55.9 | 1.12 | 56.4 | 55.6 | 77.3 | -7.8 | 0.887 | -0.3 (-5.8 to +5.0) | 1.000 | 1.4% |
| Physics-regularized neural network | Physics-regularized | 44.1 | 53.8 | 56.0 | 0.96 | 57.1 | 55.7 | 77.2 | -9.1 | 0.887 | -0.2 (-5.8 to +5.1) | 1.000 | 1.7% |
| Random forest | Direct | 47.2 | 54.9 | 56.0 | 0.05 | 56.0 | 56.0 | 77.1 | -10.8 | 0.887 | -0.2 (-6.2 to +5.7) | 1.000 | 0.0% |
| Support vector regression | Direct | 45.5 | 55.5 | 56.1 |  | 56.1 |  | 78.2 | -7.9 | 0.884 | -0.1 (-6.0 to +5.9) | 1.000 | 0.8% |
| Physics only | Physics only | 54.6 | 61.0 | 56.2 |  | 56.2 |  | 83.1 | +22.5 | 0.869 | reference |  | 0.0% |
| Physics + neural residual | Hybrid residual | 44.3 | 54.9 | 56.7 | 0.86 | 56.6 | 56.3 | 77.5 | -8.8 | 0.886 | +0.5 (-5.5 to +6.0) | 1.000 | 2.1% |
| Physics + ridge residual | Hybrid residual | 47.1 | 57.4 | 57.0 |  | 57.0 |  | 77.4 | -9.6 | 0.886 | +0.9 (-4.8 to +5.9) | 1.000 | 5.1% |
| Physics + LightGBM residual | Hybrid residual | 47.7 | 54.5 | 57.2 | 0.12 | 57.2 | 57.1 | 78.6 | -11.7 | 0.883 | +1.0 (-5.4 to +7.3) | 1.000 | 1.8% |
| Physics + XGBoost residual | Hybrid residual | 46.9 | 54.2 | 57.3 | 0.12 | 57.5 | 57.3 | 78.7 | -11.9 | 0.883 | +1.1 (-5.2 to +7.3) | 1.000 | 1.5% |
| CatBoost | Direct | 47.6 | 55.6 | 58.4 | 0.16 | 58.2 | 58.2 | 80.1 | -13.4 | 0.878 | +2.2 (-4.5 to +8.8) | 1.000 | 0.8% |
| Histogram gradient boosting | Direct | 49.6 | 56.7 | 58.5 | 0.00 | 58.5 | 58.5 | 81.1 | -12.9 | 0.875 | +2.3 (-4.3 to +9.0) | 1.000 | 0.8% |
| LightGBM | Direct | 49.5 | 56.2 | 58.5 | 0.12 | 58.6 | 58.4 | 81.2 | -13.3 | 0.875 | +2.3 (-4.3 to +9.1) | 1.000 | 0.9% |
| XGBoost | Direct | 48.6 | 55.7 | 58.6 | 0.24 | 59.0 | 58.5 | 81.0 | -13.7 | 0.876 | +2.4 (-4.2 to +9.1) | 1.000 | 0.7% |
| Ridge regression | Direct | 60.3 | 69.9 | 66.7 |  | 66.7 |  | 89.5 | -8.7 | 0.848 | +10.5 (+4.8 to +15.5) | 0.008 | 8.0% |
| Linear regression | Direct | 60.3 | 69.9 | 66.7 |  | 66.7 |  | 89.6 | -8.7 | 0.848 | +10.5 (+4.8 to +15.5) | 0.008 | 8.0% |
| Elastic net | Direct | 60.7 | 70.3 | 66.7 |  | 66.7 |  | 89.6 | -8.9 | 0.848 | +10.5 (+4.8 to +15.6) | 0.008 | 7.7% |

**NSRDB**

| Model | Family | Validation MAE | 2022 MAE | 2023 MAE | Seed spread 2023 | One seed 2023 | Average of seeds 2023 | RMSE 2023 | Bias 2023 | R² 2023 | Against physics 2023, kW | Holm p | Outside limits before clipping |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Physics-regularized neural network | Physics-regularized | 37.9 | 45.7 | 43.3 | 0.24 | 43.5 | 43.0 | 62.1 | +0.7 | 0.927 | -5.7 (-10.8 to -0.9) | 0.382 | 2.7% |
| Neural network | Direct | 38.0 | 45.0 | 43.6 | 1.24 | 43.0 | 43.1 | 62.0 | -2.1 | 0.927 | -5.4 (-10.6 to -0.4) | 0.568 | 3.9% |
| Physics + neural residual | Hybrid residual | 38.3 | 45.9 | 44.3 | 0.77 | 43.4 | 43.9 | 62.3 | -1.8 | 0.926 | -4.7 (-9.9 to +0.3) | 1.000 | 4.9% |
| Extra trees | Direct | 39.9 | 45.7 | 44.8 | 0.06 | 44.9 | 44.7 | 63.0 | -5.5 | 0.925 | -4.3 (-10.3 to +1.2) | 1.000 | 0.0% |
| Physics + random forest residual | Hybrid residual | 39.7 | 44.8 | 44.8 | 0.03 | 44.8 | 44.8 | 62.9 | -5.3 | 0.925 | -4.3 (-10.0 to +1.2) | 1.000 | 0.0% |
| Random forest | Direct | 40.3 | 45.8 | 45.5 | 0.06 | 45.5 | 45.5 | 64.0 | -6.0 | 0.922 | -3.5 (-9.6 to +2.1) | 1.000 | 0.0% |
| Physics + XGBoost residual | Hybrid residual | 39.3 | 45.3 | 45.7 | 0.20 | 45.8 | 45.6 | 63.6 | -6.0 | 0.923 | -3.4 (-9.4 to +2.3) | 1.000 | 1.3% |
| Physics + LightGBM residual | Hybrid residual | 39.5 | 45.3 | 45.8 | 0.09 | 45.9 | 45.8 | 64.1 | -5.9 | 0.922 | -3.2 (-9.2 to +2.7) | 1.000 | 1.4% |
| CatBoost | Direct | 39.9 | 46.1 | 46.4 | 0.10 | 46.6 | 46.2 | 64.9 | -6.0 | 0.920 | -2.7 (-8.9 to +3.3) | 1.000 | 1.2% |
| Physics + ridge residual | Hybrid residual | 41.4 | 49.4 | 46.5 |  | 46.5 |  | 63.7 | -5.5 | 0.923 | -2.5 (-8.2 to +2.9) | 1.000 | 6.2% |
| Support vector regression | Direct | 39.2 | 47.6 | 47.1 |  | 47.1 |  | 66.0 | -5.6 | 0.918 | -1.9 (-7.8 to +4.0) | 1.000 | 2.5% |
| XGBoost | Direct | 40.5 | 46.3 | 47.2 | 0.06 | 47.2 | 47.0 | 65.6 | -6.0 | 0.918 | -1.9 (-8.1 to +4.3) | 1.000 | 0.7% |
| LightGBM | Direct | 41.0 | 46.7 | 47.3 | 0.07 | 47.3 | 47.2 | 66.1 | -6.0 | 0.917 | -1.7 (-7.9 to +4.4) | 1.000 | 0.8% |
| Histogram gradient boosting | Direct | 41.6 | 47.2 | 47.4 | 0.00 | 47.4 | 47.4 | 66.1 | -5.7 | 0.917 | -1.6 (-7.7 to +4.3) | 1.000 | 0.8% |
| Physics only | Physics only | 47.6 | 55.2 | 49.1 |  | 49.1 |  | 74.4 | +36.1 | 0.895 | reference |  | 0.0% |
| Linear regression | Direct | 50.1 | 59.6 | 53.8 |  | 53.8 |  | 74.3 | -0.5 | 0.895 | +4.8 (-1.2 to +10.3) | 1.000 | 8.1% |
| Ridge regression | Direct | 50.1 | 59.7 | 53.9 |  | 53.9 |  | 74.3 | -0.5 | 0.895 | +4.8 (-1.1 to +10.3) | 1.000 | 8.1% |
| Elastic net | Direct | 50.6 | 60.4 | 54.3 |  | 54.3 |  | 74.8 | -0.5 | 0.894 | +5.2 (-0.7 to +10.9) | 1.000 | 8.1% |

**Does physics help learning?**

| Question | Year | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|---|
| Does adding physics help XGBoost? | 2022 | -0.93 (-1.87 to -0.01) | -1.46 (-2.19 to -0.77) | -1.03 (-1.70 to -0.30) |
| Does adding physics help XGBoost? | 2023 | -1.56 (-2.64 to -0.65) | -1.25 (-2.27 to -0.31) | -1.47 (-2.38 to -0.74) |
| Does adding physics help a random forest? | 2022 | -0.66 (-1.27 to -0.01) | -0.60 (-1.14 to +0.04) | -0.99 (-1.44 to -0.55) |
| Does adding physics help a random forest? | 2023 | -1.04 (-1.62 to -0.47) | -0.32 (-0.99 to +0.34) | -0.71 (-1.36 to -0.02) |
| Does adding physics help ridge regression? | 2022 | -2.51 (-3.19 to -1.73) | -12.50 (-16.54 to -8.09) | -10.21 (-13.59 to -6.57) |
| Does adding physics help ridge regression? | 2023 | -2.88 (-3.89 to -1.94) | -9.61 (-13.25 to -5.39) | -7.34 (-10.53 to -3.71) |
| Does adding physics help LightGBM? | 2022 | -0.86 (-1.63 to -0.08) | -1.71 (-2.45 to -0.95) | -1.46 (-2.12 to -0.75) |
| Does adding physics help LightGBM? | 2023 | -1.59 (-2.54 to -0.71) | -1.35 (-2.43 to -0.38) | -1.50 (-2.26 to -0.84) |
| Does residual learning help the neural network? | 2022 | -1.22 (-1.72 to -0.79) | +0.33 (-0.19 to +0.86) | +0.86 (+0.48 to +1.21) |
| Does residual learning help the neural network? | 2023 | -0.71 (-1.14 to -0.30) | +0.77 (+0.10 to +1.36) | +0.72 (+0.30 to +1.16) |
| Do physics penalties help the neural network? | 2022 | -0.64 (-0.92 to -0.37) | -0.75 (-1.27 to -0.21) | +0.69 (+0.31 to +0.99) |
| Do physics penalties help the neural network? | 2023 | -0.86 (-1.25 to -0.49) | +0.09 (-0.44 to +0.67) | -0.30 (-0.77 to +0.14) |

Negative favours physics.

*Run 20261230T115921Z-746b33a5, commit c0fd893f, current.*

### E18: Luck of the random seed

How much of a model's score is luck of the random seed?

**Ground sensors, 2023**

| Model | Mean MAE | Seed spread | Best seed | Worst seed | Average of five | Interval, time only | Interval, time and seeds |
|---|---|---|---|---|---|---|---|
| Random forest | 36.1 | 0.05 | 36.0 | 36.2 | 36.1 | -8.3 to -2.2 | -8.3 to -2.2 |
| XGBoost | 38.2 | 0.24 | 37.8 | 38.4 | 38.1 | -6.6 to +0.5 | -6.5 to +0.5 |
| Neural network | 37.4 | 0.54 | 36.9 | 38.3 | 37.1 | -6.5 to -1.5 | -6.5 to -1.5 |
| Extra trees | 35.6 | 0.04 | 35.5 | 35.6 | 35.6 | -8.7 to -2.8 | -8.7 to -2.8 |
| Histogram gradient boosting | 37.3 | 0.00 | 37.3 | 37.3 | 37.3 | -7.3 to -0.8 | -7.3 to -0.8 |
| LightGBM | 38.2 | 0.29 | 37.9 | 38.6 | 38.1 | -6.5 to +0.4 | -6.5 to +0.5 |
| CatBoost | 37.5 | 0.08 | 37.4 | 37.6 | 37.4 | -7.1 to -0.5 | -7.1 to -0.5 |
| Physics + random forest residual | 35.1 | 0.03 | 35.0 | 35.1 | 35.0 | -9.2 to -3.4 | -9.2 to -3.4 |
| Physics + XGBoost residual | 36.6 | 0.07 | 36.6 | 36.7 | 36.6 | -7.9 to -1.6 | -7.9 to -1.6 |
| Physics + LightGBM residual | 36.6 | 0.06 | 36.6 | 36.7 | 36.6 | -7.9 to -1.5 | -7.9 to -1.5 |
| Physics + neural residual | 36.7 | 0.41 | 36.3 | 37.2 | 36.3 | -7.2 to -2.2 | -7.3 to -2.2 |
| Physics-regularized neural network | 36.6 | 0.53 | 36.0 | 37.3 | 36.2 | -7.3 to -2.4 | -7.3 to -2.3 |

Three different quantities: one seed's score, the expected score over seeds, and the score of the averaged prediction (ensemble).

**NASA POWER, 2023**

| Model | Mean MAE | Seed spread | Best seed | Worst seed | Average of five | Interval, time only | Interval, time and seeds |
|---|---|---|---|---|---|---|---|
| Random forest | 56.0 | 0.05 | 55.9 | 56.1 | 56.0 | -6.2 to +5.7 | -6.2 to +5.7 |
| XGBoost | 58.6 | 0.24 | 58.3 | 59.0 | 58.5 | -4.2 to +9.1 | -4.2 to +9.1 |
| Neural network | 55.9 | 1.12 | 54.5 | 57.0 | 55.6 | -5.8 to +5.0 | -6.0 to +5.1 |
| Extra trees | 55.5 | 0.02 | 55.4 | 55.5 | 55.4 | -6.5 to +4.9 | -6.5 to +4.9 |
| Histogram gradient boosting | 58.5 | 0.00 | 58.5 | 58.5 | 58.5 | -4.3 to +9.0 | -4.3 to +9.0 |
| LightGBM | 58.5 | 0.12 | 58.4 | 58.6 | 58.4 | -4.3 to +9.1 | -4.2 to +9.1 |
| CatBoost | 58.4 | 0.16 | 58.2 | 58.6 | 58.2 | -4.5 to +8.8 | -4.5 to +8.8 |
| Physics + random forest residual | 55.7 | 0.05 | 55.6 | 55.8 | 55.6 | -6.4 to +5.3 | -6.4 to +5.3 |
| Physics + XGBoost residual | 57.3 | 0.12 | 57.2 | 57.5 | 57.3 | -5.2 to +7.3 | -5.2 to +7.3 |
| Physics + LightGBM residual | 57.2 | 0.12 | 57.0 | 57.3 | 57.1 | -5.4 to +7.3 | -5.4 to +7.3 |
| Physics + neural residual | 56.7 | 0.86 | 55.4 | 57.6 | 56.3 | -5.5 to +6.0 | -5.6 to +5.9 |
| Physics-regularized neural network | 56.0 | 0.96 | 55.0 | 57.1 | 55.7 | -5.8 to +5.1 | -5.9 to +5.1 |

Three different quantities: one seed's score, the expected score over seeds, and the score of the averaged prediction (ensemble).

**NSRDB, 2023**

| Model | Mean MAE | Seed spread | Best seed | Worst seed | Average of five | Interval, time only | Interval, time and seeds |
|---|---|---|---|---|---|---|---|
| Random forest | 45.5 | 0.06 | 45.5 | 45.6 | 45.5 | -9.6 to +2.1 | -9.6 to +2.1 |
| XGBoost | 47.2 | 0.06 | 47.1 | 47.2 | 47.0 | -8.1 to +4.3 | -8.1 to +4.3 |
| Neural network | 43.6 | 1.24 | 42.5 | 45.0 | 43.1 | -10.6 to -0.4 | -10.7 to -0.4 |
| Extra trees | 44.8 | 0.06 | 44.7 | 44.9 | 44.7 | -10.3 to +1.2 | -10.3 to +1.2 |
| Histogram gradient boosting | 47.4 | 0.00 | 47.4 | 47.4 | 47.4 | -7.7 to +4.3 | -7.7 to +4.3 |
| LightGBM | 47.3 | 0.07 | 47.3 | 47.4 | 47.2 | -7.9 to +4.4 | -7.9 to +4.4 |
| CatBoost | 46.4 | 0.10 | 46.3 | 46.6 | 46.2 | -8.9 to +3.3 | -8.9 to +3.3 |
| Physics + random forest residual | 44.8 | 0.03 | 44.8 | 44.8 | 44.8 | -10.0 to +1.2 | -10.0 to +1.2 |
| Physics + XGBoost residual | 45.7 | 0.20 | 45.4 | 45.9 | 45.6 | -9.4 to +2.3 | -9.3 to +2.4 |
| Physics + LightGBM residual | 45.8 | 0.09 | 45.7 | 45.9 | 45.8 | -9.2 to +2.7 | -9.3 to +2.7 |
| Physics + neural residual | 44.3 | 0.77 | 43.4 | 45.3 | 43.9 | -9.9 to +0.3 | -9.9 to +0.3 |
| Physics-regularized neural network | 43.3 | 0.24 | 43.0 | 43.5 | 43.0 | -10.8 to -0.9 | -10.6 to -0.9 |

Three different quantities: one seed's score, the expected score over seeds, and the score of the averaged prediction (ensemble).

*Run 20261230T115947Z-aed41004, commit c0fd893f, current.*

### E06: Which inputs matter?

Remove one input group at a time from the hybrid XGBoost model. Five seeds, same loss for means and intervals.

**Ground sensors**

| Variant | MAE 2022 | MAE 2023 | Change 2023, kW |
|---|---|---|---|
| Full hybrid | 37.7 | 36.6 | reference |
| Without physics estimate as an input | 37.8 | 36.7 | +0.1 (-0.1 to +0.2) |
| Without temperature | 37.8 | 35.8 | -0.8 (-1.5 to -0.4) |
| Without wind | 37.9 | 36.3 | -0.3 (-0.6 to -0.2) |
| Without sun position | 38.6 | 37.1 | +0.5 (+0.2 to +0.8) |
| Without season | 37.7 | 36.8 | +0.1 (-1.1 to +1.3) |
| Without time of day | 37.7 | 36.6 | -0.0 (-0.2 to +0.1) |
| Without irradiance | 37.8 | 36.6 | +0.0 (-0.1 to +0.1) |
| Without irradiance and physics | 39.1 | 37.0 | +0.3 (-0.8 to +1.2) |
| Without residual learning (direct XGBoost) | 38.6 | 38.2 | +1.6 (+0.7 to +2.6) |
| Without machine learning (physics only) | 44.9 | 41.5 | +4.9 (+1.6 to +7.9) |

**NASA POWER**

| Variant | MAE 2022 | MAE 2023 | Change 2023, kW |
|---|---|---|---|
| Full hybrid | 54.2 | 57.3 | reference |
| Without physics estimate as an input | 54.3 | 57.3 | -0.1 (-0.3 to +0.2) |
| Without temperature | 54.2 | 55.7 | -1.7 (-3.0 to -0.6) |
| Without wind | 54.1 | 56.9 | -0.5 (-1.0 to -0.0) |
| Without sun position | 54.5 | 57.4 | +0.1 (-0.2 to +0.3) |
| Without season | 55.0 | 57.2 | -0.2 (-2.3 to +1.8) |
| Without time of day | 54.3 | 57.3 | -0.1 (-0.2 to +0.1) |
| Without irradiance | 53.4 | 57.4 | +0.1 (-0.7 to +0.8) |
| Without irradiance and physics | 53.5 | 55.7 | -1.6 (-4.1 to +0.9) |
| Without residual learning (direct XGBoost) | 55.7 | 58.6 | +1.2 (+0.3 to +2.3) |
| Without machine learning (physics only) | 61.0 | 56.2 | -1.1 (-7.3 to +5.2) |

**NSRDB**

| Variant | MAE 2022 | MAE 2023 | Change 2023, kW |
|---|---|---|---|
| Full hybrid | 45.3 | 45.7 | reference |
| Without physics estimate as an input | 45.6 | 45.7 | +0.0 (-0.2 to +0.2) |
| Without temperature | 45.4 | 44.4 | -1.3 (-2.2 to -0.6) |
| Without wind | 45.4 | 45.6 | -0.1 (-0.4 to +0.2) |
| Without sun position | 45.4 | 45.8 | +0.1 (-0.0 to +0.2) |
| Without season | 45.8 | 45.7 | +0.0 (-1.7 to +1.8) |
| Without time of day | 45.1 | 45.6 | -0.1 (-0.2 to +0.0) |
| Without irradiance | 45.5 | 46.1 | +0.4 (-0.4 to +1.3) |
| Without irradiance and physics | 47.0 | 45.4 | -0.3 (-1.9 to +1.0) |
| Without residual learning (direct XGBoost) | 46.3 | 47.2 | +1.5 (+0.7 to +2.4) |
| Without machine learning (physics only) | 55.2 | 49.1 | +3.4 (-2.3 to +9.4) |

*Run 20261230T115332Z-ba334a88, commit c0fd893f, current.*

### E24: Which physics penalty matters?

Which physics penalty of the network does anything? Same architecture, budget and seeds; only the weights change.

**NSRDB inputs, five seeds**

| Variant | Validation MAE | 2022 MAE | 2023 MAE | Change 2023, kW | Outside limits 2023 | Output at night, kW | Epochs |
|---|---|---|---|---|---|---|---|
| No penalties | 37.7 | 45.1 | 43.7 | reference | 2.92% | 14.0 | 33 |
| All penalties (published) | 37.9 | 45.7 | 43.3 | -0.43 (-1.02 to +0.21) | 2.70% | 8.7 | 35 |
| Only closeness to physics | 37.2 | 44.7 | 42.3 | -1.47 (-2.03 to -0.89) | 2.12% | 12.8 | 37 |
| Only no negative power | 37.7 | 45.2 | 43.8 | +0.05 (-0.01 to +0.10) | 2.51% | 13.0 | 33 |
| Only AC limit | 37.7 | 45.2 | 43.7 | +0.00 (-0.02 to +0.03) | 3.13% | 13.9 | 33 |
| Only darkness | 38.0 | 45.9 | 44.2 | +0.45 (+0.17 to +0.69) | 3.47% | 8.1 | 30 |
| All, ten times weaker | 37.8 | 45.6 | 43.9 | +0.19 (-0.36 to +0.65) | 4.66% | 9.7 | 33 |
| All, ten times stronger | 39.0 | 46.9 | 41.3 | -2.42 (-5.02 to +0.31) | 0.69% | 3.8 | 41 |

This is a physics-regularized network: soft penalties are added to the loss. No differential equation is solved, so it is not a physics-informed neural network in the strict sense.

*Run 20261230T113802Z-d18f3060, commit c0fd893f, current.*

### E25: Combining models

Averages, weights and stacking against the strongest single model chosen on validation. Stacking uses only predictions of later, unseen folds.

**Ground sensors**

| Combination | 2022 MAE | Change 2022 | 2023 MAE | Change 2023 |
|---|---|---|---|---|
| Best single model | 37.2 | reference | 37.1 | reference |
| Simple average | 37.4 | +0.2 (-0.7 to +1.4) | 35.3 | -1.7 (-2.9 to -0.5) |
| Validation-weighted | 37.2 | +0.0 (-0.9 to +1.1) | 35.4 | -1.7 (-2.9 to -0.4) |
| Stacking | 36.3 | -0.9 (-2.4 to +0.8) | 33.7 | -3.4 (-5.3 to -1.5) |
| Model chosen by sky condition | 36.1 | -1.1 (-1.6 to -0.5) | 35.3 | -1.8 (-2.5 to -1.1) |
| Average, pulled to physics when members disagree | 38.1 | +1.0 (-0.1 to +2.2) | 34.7 | -2.3 (-3.7 to -1.0) |

Best single model on validation: Physics + neural residual. Stacking weights: Physics only 0.24, Random forest 0.51, Physics + random forest residual 0.17, Physics + XGBoost residual 0.09. One random seed per member. The best single model is chosen on validation data, as it would be in practice.

**NSRDB**

| Combination | 2022 MAE | Change 2022 | 2023 MAE | Change 2023 |
|---|---|---|---|---|
| Best single model | 45.0 | reference | 43.5 | reference |
| Simple average | 45.5 | +0.5 (-0.6 to +1.6) | 43.0 | -0.5 (-2.0 to +0.8) |
| Validation-weighted | 45.1 | +0.1 (-0.9 to +1.2) | 43.2 | -0.3 (-1.6 to +1.0) |
| Stacking | 45.2 | +0.2 (-1.0 to +1.4) | 43.6 | +0.1 (-1.3 to +1.5) |
| Model chosen by sky condition | 45.3 | +0.3 (-0.4 to +0.9) | 43.7 | +0.2 (-0.5 to +0.9) |
| Average, pulled to physics when members disagree | 46.0 | +1.1 (-0.6 to +2.7) | 41.4 | -2.1 (-4.0 to -0.0) |

Best single model on validation: Physics-regularized neural network. Stacking weights: Physics only 0.15, Random forest 0.16, Physics + random forest residual 0.03, Physics + XGBoost residual 0.44, Physics + neural residual 0.21. One random seed per member. The best single model is chosen on validation data, as it would be in practice.

*Run 20261230T115214Z-6143b597, commit c0fd893f, current.*

### E20: Learning from weather without meter values

Pretraining on weather without meter values, then fine-tuning with few or many labelled days.

**2022, MAE kW**

| Labelled days | Share | From scratch | Pretrained, then tuned | Pretrained, encoder fixed | Tuned minus scratch |
|---|---|---|---|---|---|
| 7 | 1% | 61.2 | 71.0 | 71.5 | +9.8 (+8.2 to +12.0) |
| 35 | 5% | 49.5 | 50.4 | 52.8 | +0.9 (+0.0 to +1.6) |
| 71 | 10% | 47.9 | 48.6 | 51.5 | +0.7 (-0.3 to +1.8) |
| 179 | 25% | 46.9 | 46.9 | 49.4 | +0.0 (-0.5 to +0.6) |
| 718 | 100% | 45.3 | 45.7 | 47.3 | +0.4 (-0.1 to +0.9) |

Physics alone: 55.2 kW. Hidden inputs are chosen only among values that really exist. Rows with real gaps are removed before masking. Validation labels are used for early stopping in every variant.

**2023, MAE kW**

| Labelled days | Share | From scratch | Pretrained, then tuned | Pretrained, encoder fixed | Tuned minus scratch |
|---|---|---|---|---|---|
| 7 | 1% | 59.6 | 71.8 | 69.2 | +12.2 (+10.6 to +14.2) |
| 35 | 5% | 48.9 | 51.5 | 52.3 | +2.6 (+1.6 to +3.5) |
| 71 | 10% | 46.5 | 46.5 | 50.1 | +0.0 (-0.9 to +0.9) |
| 179 | 25% | 45.7 | 45.5 | 47.9 | -0.2 (-0.8 to +0.4) |
| 718 | 100% | 43.6 | 44.0 | 45.7 | +0.4 (-0.1 to +1.0) |

Physics alone: 49.1 kW. Hidden inputs are chosen only among values that really exist. Rows with real gaps are removed before masking. Validation labels are used for early stopping in every variant.

*Run 20261230T114643Z-7c5f1fa7, commit c0fd893f, current.*

### E27: Accuracy against computing cost

Accuracy against computing cost. A model is on the frontier when no other is both faster and more accurate.

**Ground sensors**

| Model | Validation MAE | 2023 MAE | Training, s | Size, KB | On the frontier |
|---|---|---|---|---|---|
| Physics + neural residual | 30.3 | 36.7 | 1.15 | 28 | Yes |
| Physics-regularized neural network | 30.6 | 36.6 | 2.70 | 31 | No |
| Physics + random forest residual | 30.7 | 35.1 | 1.63 | 21,781 | No |
| Neural network | 30.9 | 37.4 | 1.63 | 29 | No |
| Extra trees | 31.2 | 35.6 | 0.71 | 51,552 | Yes |
| Physics + XGBoost residual | 31.3 | 36.6 | 0.52 | 455 | Yes |
| Random forest | 31.4 | 36.1 | 1.38 | 35,457 | No |
| Physics + LightGBM residual | 31.4 | 36.6 | 0.14 | 450 | Yes |
| CatBoost | 31.7 | 37.5 | 1.40 | 553 | No |
| Histogram gradient boosting | 32.0 | 37.3 | 0.63 | 1,064 | No |
| XGBoost | 32.1 | 38.2 | 0.70 | 913 | No |
| LightGBM | 32.3 | 38.2 | 0.30 | 1,160 | No |
| Support vector regression | 32.5 | 37.9 | 2.69 | 463 | No |
| Physics + ridge residual | 34.4 | 40.6 | 0.00 | 1 | Yes |
| Linear regression | 38.0 | 43.5 | 0.00 | 1 | Yes |
| Ridge regression | 38.0 | 43.5 | 0.00 | 1 | Yes |
| Elastic net | 38.6 | 43.7 | 0.01 | 1 | No |
| Physics only | 39.1 | 41.5 | 0.00 | 0 | Yes |

The frontier uses validation error and training time on this laptop.

**NASA POWER**

| Model | Validation MAE | 2023 MAE | Training, s | Size, KB | On the frontier |
|---|---|---|---|---|---|
| Neural network | 43.5 | 55.9 | 1.63 | 29 | Yes |
| Physics-regularized neural network | 44.1 | 56.0 | 2.70 | 31 | No |
| Physics + neural residual | 44.3 | 56.7 | 1.15 | 28 | Yes |
| Support vector regression | 45.5 | 56.1 | 2.69 | 463 | No |
| Physics + random forest residual | 46.4 | 55.7 | 1.63 | 21,781 | No |
| Extra trees | 46.7 | 55.5 | 0.71 | 51,552 | Yes |
| Physics + XGBoost residual | 46.9 | 57.3 | 0.52 | 455 | Yes |
| Physics + ridge residual | 47.1 | 57.0 | 0.00 | 1 | Yes |
| Random forest | 47.2 | 56.0 | 1.38 | 35,457 | No |
| CatBoost | 47.6 | 58.4 | 1.40 | 553 | No |
| Physics + LightGBM residual | 47.7 | 57.2 | 0.14 | 450 | No |
| XGBoost | 48.6 | 58.6 | 0.70 | 913 | No |
| LightGBM | 49.5 | 58.5 | 0.30 | 1,160 | No |
| Histogram gradient boosting | 49.6 | 58.5 | 0.63 | 1,064 | No |
| Physics only | 54.6 | 56.2 | 0.00 | 0 | Yes |
| Linear regression | 60.3 | 66.7 | 0.00 | 1 | No |
| Ridge regression | 60.3 | 66.7 | 0.00 | 1 | No |
| Elastic net | 60.7 | 66.7 | 0.01 | 1 | No |

The frontier uses validation error and training time on this laptop.

**NSRDB**

| Model | Validation MAE | 2023 MAE | Training, s | Size, KB | On the frontier |
|---|---|---|---|---|---|
| Physics-regularized neural network | 37.9 | 43.3 | 2.70 | 31 | Yes |
| Neural network | 38.0 | 43.6 | 1.63 | 29 | Yes |
| Physics + neural residual | 38.3 | 44.3 | 1.15 | 28 | Yes |
| Support vector regression | 39.2 | 47.1 | 2.69 | 463 | No |
| Physics + XGBoost residual | 39.3 | 45.7 | 0.52 | 455 | Yes |
| Physics + LightGBM residual | 39.5 | 45.8 | 0.14 | 450 | Yes |
| Physics + random forest residual | 39.7 | 44.8 | 1.63 | 21,781 | No |
| Extra trees | 39.9 | 44.8 | 0.71 | 51,552 | No |
| CatBoost | 39.9 | 46.4 | 1.40 | 553 | No |
| Random forest | 40.3 | 45.5 | 1.38 | 35,457 | No |
| XGBoost | 40.5 | 47.2 | 0.70 | 913 | No |
| LightGBM | 41.0 | 47.3 | 0.30 | 1,160 | No |
| Physics + ridge residual | 41.4 | 46.5 | 0.00 | 1 | Yes |
| Histogram gradient boosting | 41.6 | 47.4 | 0.63 | 1,064 | No |
| Physics only | 47.6 | 49.1 | 0.00 | 0 | Yes |
| Linear regression | 50.1 | 53.8 | 0.00 | 1 | No |
| Ridge regression | 50.1 | 53.9 | 0.00 | 1 | No |
| Elastic net | 50.6 | 54.3 | 0.01 | 1 | No |

The frontier uses validation error and training time on this laptop.

*Run 20261230T120211Z-9499b90d, commit c0fd893f, current.*

### E12: Computing cost

Measured on this computer: training time, prediction time, stored size and Python memory.

**Measured on the development laptop, CPU only**

| Model | Training, s | Prediction, ms per 1,000 h | Size, KB | Python memory, MB |
|---|---|---|---|---|
| Physics only | 0.00 | 0.8 | 0 | 0 |
| Linear regression | 0.00 | 0.9 | 1 | 3 |
| Ridge regression | 0.00 | 1.1 | 1 | 3 |
| Random forest | 1.70 | 21.4 | 35,457 | 3 |
| XGBoost | 0.96 | 3.4 | 913 | 2 |
| Support vector regression | 5.89 | 581.1 | 463 | 4 |
| Neural network | 1.75 | 1.4 | 29 | 3 |
| Elastic net | 0.01 | 0.8 | 1 | 3 |
| Extra trees | 0.67 | 15.0 | 51,552 | 2 |
| Histogram gradient boosting | 0.71 | 7.3 | 1,064 | 4 |
| LightGBM | 0.29 | 10.2 | 1,160 | 5 |
| CatBoost | 1.29 | 1.5 | 553 | 2 |
| Physics + ridge residual | 0.00 | 0.8 | 1 | 3 |
| Physics + random forest residual | 1.58 | 15.0 | 21,781 | 3 |
| Physics + XGBoost residual | 0.48 | 2.0 | 455 | 2 |
| Physics + LightGBM residual | 0.18 | 6.0 | 450 | 3 |
| Physics + neural residual | 0.98 | 1.1 | 28 | 4 |
| Physics-regularized neural network | 2.47 | 1.2 | 31 | 4 |

python_peak_mb counts Python-managed memory only; native library buffers are not included.

*Run 20261230T120125Z-d71a4a87, commit c0fd893f, current.*

## Uncertainty and forecasts

### E10: Reliability of the ranges

Split conformal ranges and quantile regression at 80, 90 and 95 percent, against achieved coverage.

**Share of hours inside the range**

| Source | Aim | Conformal 2022 | Conformal 2023 | Width 2023, kW | Quantile model 2023 | Width 2023, kW |
|---|---|---|---|---|---|---|
| Ground sensors | 80% | 78.7% | 80.5% | 109 | 75.8% | 114 |
| Ground sensors | 90% | 90.1% | 89.5% | 141 | 89.4% | 224 |
| Ground sensors | 95% | 95.8% | 95.3% | 175 | 94.9% | 379 |
| NASA POWER | 80% | 82.4% | 77.5% | 162 | 74.9% | 172 |
| NASA POWER | 90% | 91.5% | 88.6% | 223 | 89.0% | 279 |
| NASA POWER | 95% | 95.8% | 94.3% | 283 | 94.5% | 412 |
| NSRDB | 80% | 83.8% | 80.6% | 142 | 76.3% | 137 |
| NSRDB | 90% | 92.5% | 89.8% | 183 | 88.9% | 242 |
| NSRDB | 95% | 96.4% | 94.8% | 223 | 94.4% | 390 |

*Run 20261230T113556Z-eea8786d, commit c0fd893f, current.*

### E26: Ranges by season, brightness and hour

Six ways to make a range, at three levels, by season, brightness and hour.

**Ground sensors, 2022, 90% aim**

| Method | Achieved | Width, kW | Interval score | Winter | Summer | Dim (0-200) | Bright (over 800) |
|---|---|---|---|---|---|---|---|
| Conformal by output level (used by the pages) | 90.1% | 141 | 177 | 99% | 87% | 87% | 92% |
| Conformal, one width | 89.3% | 138 | 181 | 99% | 87% | 97% | 85% |
| Conformal, last 90 days | 88.8% | 137 | 180 | 91% | 91% | 97% | 83% |
| Quantile model | 89.6% | 224 | 248 | 91% | 90% | 92% | 83% |
| Quantile model + conformal | 89.6% | 224 | 248 | 91% | 90% | 92% | 83% |
| Five networks, calibrated | 91.5% | 145 | 183 | 98% | 90% | 98% | 87% |
| Dropout, calibrated | 90.0% | 157 | 197 | 97% | 87% | 92% | 99% |

Conformal coverage is only guaranteed when later hours behave like the calibration hours. Weather and plants change, so achieved coverage is measured, not assumed.

**Ground sensors, 2023, 90% aim**

| Method | Achieved | Width, kW | Interval score | Winter | Summer | Dim (0-200) | Bright (over 800) |
|---|---|---|---|---|---|---|---|
| Conformal by output level (used by the pages) | 89.5% | 141 | 208 | 96% | 81% | 93% | 85% |
| Conformal, one width | 87.8% | 138 | 224 | 93% | 79% | 99% | 77% |
| Conformal, last 90 days | 87.7% | 145 | 225 | 80% | 84% | 99% | 77% |
| Quantile model | 89.4% | 224 | 272 | 86% | 87% | 95% | 81% |
| Quantile model + conformal | 89.4% | 224 | 272 | 86% | 87% | 95% | 81% |
| Five networks, calibrated | 88.5% | 141 | 226 | 89% | 80% | 98% | 81% |
| Dropout, calibrated | 89.0% | 155 | 230 | 96% | 80% | 92% | 95% |

Conformal coverage is only guaranteed when later hours behave like the calibration hours. Weather and plants change, so achieved coverage is measured, not assumed.

**NSRDB, 2022, 90% aim**

| Method | Achieved | Width, kW | Interval score | Winter | Summer | Dim (0-200) | Bright (over 800) |
|---|---|---|---|---|---|---|---|
| Conformal by output level (used by the pages) | 92.5% | 183 | 237 | 93% | 91% | 90% | 96% |
| Conformal, one width | 93.2% | 182 | 245 | 93% | 94% | 97% | 96% |
| Conformal, last 90 days | 90.0% | 164 | 246 | 93% | 90% | 95% | 91% |
| Quantile model | 89.7% | 242 | 278 | 90% | 92% | 91% | 84% |
| Quantile model + conformal | 89.7% | 242 | 278 | 90% | 92% | 91% | 84% |
| Five networks, calibrated | 92.5% | 177 | 230 | 92% | 93% | 97% | 94% |
| Dropout, calibrated | 91.2% | 196 | 259 | 90% | 92% | 90% | 99% |

Conformal coverage is only guaranteed when later hours behave like the calibration hours. Weather and plants change, so achieved coverage is measured, not assumed.

**NSRDB, 2023, 90% aim**

| Method | Achieved | Width, kW | Interval score | Winter | Summer | Dim (0-200) | Bright (over 800) |
|---|---|---|---|---|---|---|---|
| Conformal by output level (used by the pages) | 89.8% | 183 | 260 | 93% | 85% | 92% | 83% |
| Conformal, one width | 88.7% | 183 | 273 | 92% | 84% | 98% | 81% |
| Conformal, last 90 days | 89.8% | 185 | 276 | 87% | 87% | 98% | 84% |
| Quantile model | 88.9% | 242 | 305 | 90% | 87% | 93% | 80% |
| Quantile model + conformal | 88.9% | 242 | 305 | 90% | 87% | 93% | 80% |
| Five networks, calibrated | 90.0% | 178 | 272 | 92% | 83% | 97% | 88% |
| Dropout, calibrated | 91.5% | 194 | 268 | 93% | 89% | 92% | 96% |

Conformal coverage is only guaranteed when later hours behave like the calibration hours. Weather and plants change, so achieved coverage is measured, not assumed.

The quantile model with and without conformal correction gives the same numbers because the correction is exactly 0 kW: in 2% of calibration hours the predicted and the measured output are both zero, and the 90% point of the scores falls among these hours.

*Run 20261230T113829Z-1f2fcc92, commit c0fd893f, current.*

### E13: Forecasts for seven horizons



**2022: average over all hours up to the horizon, MAE kW**

| Model | Future weather | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|---|
| Persistence | unknown | 25.6 | 109.5 | 140.9 | 139.4 | 146.2 | 150.0 | 158.6 |
| Same hour yesterday | unknown | 68.9 | 78.6 | 78.6 | 78.6 | 85.6 | 89.8 | 98.7 |
| Same hour last week | unknown | 91.3 | 105.7 | 105.7 | 105.4 | 105.1 | 105.0 | 104.7 |
| XGBoost on recent output | unknown | 41.8 | 68.9 | 76.3 | 79.0 | 83.6 | 85.7 | 90.5 |
| LSTM | unknown | 88.5 | 99.9 | 99.7 | 98.6 | 98.6 | 98.5 | 98.1 |
| GRU | unknown | 89.2 | 100.7 | 100.4 | 99.8 | 99.8 | 99.7 | 99.3 |
| Temporal convolution | unknown | 92.4 | 101.9 | 101.7 | 101.7 | 101.7 | 101.7 | 101.2 |
| Temporal transformer (small) | unknown | 93.1 | 100.8 | 100.5 | 100.5 | 100.3 | 100.1 | 99.2 |
| Temporal Fusion Transformer | unknown | 81.1 | 90.8 | 91.0 | 91.1 | 91.4 | 91.8 | 91.7 |
| LSTM with future weather | known (oracle) | 88.8 | 98.8 | 98.0 | 97.3 | 97.3 | 97.3 | 96.8 |
| GRU with future weather | known (oracle) | 75.8 | 88.4 | 89.4 | 89.1 | 89.3 | 89.5 | 89.6 |
| Temporal transformer (small) with future weather | known (oracle) | 55.6 | 68.1 | 69.4 | 69.8 | 70.8 | 71.5 | 72.8 |

**2022: error at exactly this lead, MAE kW**

| Model | Future weather | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|---|
| Persistence | unknown | 25.6 | 165.3 | 160.8 | 70.1 | 81.2 | 88.9 | 88.5 |
| Same hour yesterday | unknown | 68.9 | 70.0 | 70.0 | 70.1 | 81.6 | 89.2 | 89.1 |
| Same hour last week | unknown | 91.3 | 91.2 | 91.2 | 90.5 | 90.3 | 89.7 | 89.1 |
| XGBoost on recent output | unknown | 41.8 | 72.3 | 73.9 | 74.5 | 80.0 | 81.4 | 83.8 |
| LSTM | unknown | 88.5 | 94.0 | 91.1 | 90.3 | 90.8 | 91.0 | 90.5 |
| GRU | unknown | 89.2 | 97.4 | 93.3 | 93.5 | 93.8 | 94.0 | 93.4 |
| Temporal convolution | unknown | 92.4 | 98.4 | 95.0 | 95.4 | 95.8 | 96.0 | 95.3 |
| Temporal transformer (small) | unknown | 93.1 | 94.0 | 93.0 | 93.7 | 93.5 | 93.2 | 92.3 |
| Temporal Fusion Transformer | unknown | 81.1 | 83.9 | 84.0 | 84.6 | 85.4 | 85.9 | 85.4 |
| LSTM with future weather | known (oracle) | 88.8 | 92.2 | 89.6 | 90.8 | 91.1 | 91.3 | 90.8 |
| GRU with future weather | known (oracle) | 75.8 | 81.9 | 82.0 | 79.7 | 80.4 | 80.7 | 80.5 |
| Temporal transformer (small) with future weather | known (oracle) | 55.6 | 62.7 | 62.9 | 62.1 | 63.7 | 64.8 | 66.2 |

**2023: average over all hours up to the horizon, MAE kW**

| Model | Future weather | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|---|
| Persistence | unknown | 28.1 | 98.5 | 125.0 | 125.2 | 131.9 | 134.4 | 142.0 |
| Same hour yesterday | unknown | 68.9 | 84.8 | 84.9 | 84.6 | 90.3 | 92.8 | 100.1 |
| Same hour last week | unknown | 83.2 | 104.1 | 104.1 | 104.1 | 104.3 | 104.3 | 104.1 |
| XGBoost on recent output | unknown | 34.5 | 66.9 | 73.6 | 75.9 | 80.3 | 82.2 | 86.4 |
| LSTM | unknown | 68.8 | 90.4 | 91.5 | 89.2 | 89.4 | 89.4 | 88.9 |
| GRU | unknown | 68.3 | 90.0 | 90.5 | 88.8 | 89.0 | 89.0 | 88.6 |
| Temporal convolution | unknown | 72.4 | 89.4 | 89.4 | 89.2 | 89.5 | 89.4 | 89.1 |
| Temporal transformer (small) | unknown | 74.9 | 88.4 | 88.4 | 88.4 | 88.3 | 88.1 | 87.2 |
| Temporal Fusion Transformer | unknown | 67.0 | 85.0 | 85.1 | 85.2 | 85.1 | 85.0 | 85.3 |
| LSTM with future weather | known (oracle) | 68.0 | 87.7 | 87.4 | 85.7 | 85.8 | 85.7 | 85.3 |
| GRU with future weather | known (oracle) | 53.6 | 77.1 | 78.0 | 78.1 | 78.4 | 78.4 | 78.1 |
| Temporal transformer (small) with future weather | known (oracle) | 36.6 | 57.9 | 59.2 | 59.6 | 60.1 | 60.5 | 61.2 |

**2023: error at exactly this lead, MAE kW**

| Model | Future weather | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|---|
| Persistence | unknown | 28.1 | 135.0 | 133.3 | 76.2 | 84.3 | 86.5 | 89.9 |
| Same hour yesterday | unknown | 68.9 | 77.0 | 77.0 | 76.0 | 84.2 | 86.5 | 90.1 |
| Same hour last week | unknown | 83.2 | 90.7 | 90.7 | 90.7 | 91.0 | 90.5 | 90.1 |
| XGBoost on recent output | unknown | 34.5 | 69.3 | 69.0 | 71.8 | 76.4 | 75.8 | 78.8 |
| LSTM | unknown | 68.8 | 80.8 | 77.5 | 76.6 | 76.5 | 76.2 | 74.7 |
| GRU | unknown | 68.3 | 84.4 | 79.3 | 79.2 | 79.2 | 78.9 | 77.1 |
| Temporal convolution | unknown | 72.4 | 84.9 | 80.6 | 81.8 | 81.5 | 81.4 | 79.6 |
| Temporal transformer (small) | unknown | 74.9 | 81.0 | 80.0 | 80.4 | 80.0 | 79.4 | 77.3 |
| Temporal Fusion Transformer | unknown | 67.0 | 73.8 | 73.8 | 74.0 | 73.5 | 73.2 | 72.4 |
| LSTM with future weather | known (oracle) | 68.0 | 76.2 | 72.9 | 75.8 | 75.7 | 75.4 | 73.8 |
| GRU with future weather | known (oracle) | 53.6 | 63.8 | 63.9 | 62.4 | 62.7 | 62.7 | 61.4 |
| Temporal transformer (small) with future weather | known (oracle) | 36.6 | 46.2 | 46.3 | 46.4 | 47.1 | 48.3 | 47.5 |

**Against the simple reference, 24-hour window**

| Model | 2022 | 2023 |
|---|---|---|
| Persistence | +60.8 (+45.7 to +76.6) | +40.6 (+26.2 to +55.2) |
| Same hour last week | +26.8 (+10.3 to +46.5) | +19.5 (+10.3 to +31.2) |
| XGBoost on recent output | +0.4 (-9.7 to +14.0) | -8.7 (-14.3 to -3.1) |
| LSTM | +20.0 (+3.4 to +38.9) | +4.7 (-3.8 to +12.5) |
| GRU | +21.2 (+4.7 to +40.5) | +4.2 (-4.5 to +12.2) |
| Temporal convolution | +23.1 (+6.5 to +42.3) | +4.6 (-4.6 to +13.0) |
| Temporal transformer (small) | +21.9 (+5.2 to +41.6) | +3.8 (-5.6 to +12.2) |
| Temporal Fusion Transformer | +12.5 (-3.8 to +32.9) | +0.6 (-7.7 to +8.7) |
| LSTM with future weather | +18.7 (+1.9 to +37.7) | +1.1 (-8.1 to +9.4) |
| GRU with future weather | +10.5 (-6.8 to +29.9) | -6.5 (-16.5 to +2.7) |
| Temporal transformer (small) with future weather | -8.8 (-24.1 to +9.5) | -25.0 (-37.1 to -14.2) |

Difference from 'same hour yesterday'. Negative is better.

**Start times and boundaries**

| Year | Horizon | Start times | Last target | Period ends | Hours scored | Hours with a reading |
|---|---|---|---|---|---|---|
| 2022 | 1 h | 1460 | 2023-01-01T02:00 | 2023-01-01T08:00 | 687 | 687 |
| 2022 | 6 h | 1460 | 2023-01-01T07:00 | 2023-01-01T08:00 | 4,174 | 4,174 |
| 2022 | 12 h | 1459 | 2023-01-01T07:00 | 2023-01-01T08:00 | 8,348 | 8,348 |
| 2022 | 24 h | 1457 | 2023-01-01T07:00 | 2023-01-01T08:00 | 16,672 | 16,672 |
| 2022 | 48 h | 1453 | 2023-01-01T07:00 | 2023-01-01T08:00 | 33,280 | 33,280 |
| 2022 | 72 h | 1449 | 2023-01-01T07:00 | 2023-01-01T08:00 | 49,823 | 49,823 |
| 2022 | 168 h | 1433 | 2023-01-01T07:00 | 2023-01-01T08:00 | 115,315 | 115,315 |
| 2023 | 1 h | 1216 | 2023-11-01T02:00 | 2023-11-01T07:00 | 618 | 624 |
| 2023 | 6 h | 1215 | 2023-11-01T01:00 | 2023-11-01T07:00 | 3,596 | 3,624 |
| 2023 | 12 h | 1214 | 2023-11-01T01:00 | 2023-11-01T07:00 | 7,187 | 7,243 |
| 2023 | 24 h | 1212 | 2023-11-01T01:00 | 2023-11-01T07:00 | 14,347 | 14,459 |
| 2023 | 48 h | 1208 | 2023-11-01T01:00 | 2023-11-01T07:00 | 28,622 | 28,846 |
| 2023 | 72 h | 1204 | 2023-11-01T01:00 | 2023-11-01T07:00 | 42,824 | 43,160 |
| 2023 | 168 h | 1188 | 2023-11-01T01:00 | 2023-11-01T07:00 | 98,928 | 99,656 |

Times in UTC. Every target lies before the end of its period.

*Run 20261230T120555Z-9494d78e, commit c0fd893f, current.*

### E19: Deep forecasting models with several seeds

Temporal convolution, small transformer and Temporal Fusion Transformer with three seeds each, against strong simple references.

**2022: average over the window, MAE kW (spread over 3 seeds)**

| Model | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|
| Persistence | 25.6 | 109.5 | 140.9 | 139.4 | 146.2 | 150.0 | 158.6 |
| Same hour yesterday | 68.9 | 78.6 | 78.6 | 78.6 | 85.6 | 89.8 | 98.7 |
| Same hour last week | 91.3 | 105.7 | 105.7 | 105.4 | 105.1 | 105.0 | 104.7 |
| XGBoost on recent output | 41.8 | 68.9 | 76.3 | 79.0 | 83.6 | 85.7 | 90.5 |
| Temporal convolution | 92.0 ± 1.7 | 101.0 ± 1.0 | 100.9 ± 0.7 | 100.9 ± 0.8 | 100.9 ± 0.8 | 100.8 ± 0.8 | 100.3 ± 0.8 |
| Temporal transformer (small) | 92.4 ± 1.5 | 100.4 ± 0.6 | 100.0 ± 0.4 | 99.9 ± 0.5 | 99.7 ± 0.5 | 99.5 ± 0.5 | 98.7 ± 0.4 |
| Temporal Fusion Transformer | 83.4 ± 3.0 | 93.6 ± 2.9 | 93.7 ± 2.6 | 93.6 ± 2.4 | 93.5 ± 2.0 | 93.5 ± 1.6 | 92.9 ± 1.2 |

**2023: average over the window, MAE kW (spread over 3 seeds)**

| Model | 1 h | 6 h | 12 h | 24 h | 48 h | 72 h | 168 h |
|---|---|---|---|---|---|---|---|
| Persistence | 28.1 | 98.5 | 125.0 | 125.2 | 131.9 | 134.4 | 142.0 |
| Same hour yesterday | 68.9 | 84.8 | 84.9 | 84.6 | 90.3 | 92.8 | 100.1 |
| Same hour last week | 83.2 | 104.1 | 104.1 | 104.1 | 104.3 | 104.3 | 104.1 |
| XGBoost on recent output | 34.5 | 66.9 | 73.6 | 75.9 | 80.3 | 82.2 | 86.4 |
| Temporal convolution | 71.7 ± 1.9 | 88.4 ± 1.0 | 88.4 ± 0.9 | 88.3 ± 0.8 | 88.5 ± 0.8 | 88.5 ± 0.8 | 88.1 ± 0.9 |
| Temporal transformer (small) | 74.3 ± 1.0 | 88.3 ± 0.1 | 88.2 ± 0.4 | 88.1 ± 0.5 | 88.0 ± 0.5 | 87.8 ± 0.5 | 87.0 ± 0.5 |
| Temporal Fusion Transformer | 68.8 ± 1.6 | 86.7 ± 1.5 | 86.6 ± 1.3 | 86.4 ± 1.1 | 86.1 ± 0.9 | 85.9 ± 0.9 | 85.3 ± 0.6 |

**80% range of the Temporal Fusion Transformer, first 24 hours**

| Year | Achieved | Width, kW |
|---|---|---|
| 2022 | 67.8% | 247 |
| 2023 | 78.7% | 260 |

Rows marked as oracle were given weather that nobody could have known in advance. They show the most a perfect weather forecast could add. Past satellite values are assumed to be available at once; the real archive arrives later.

*Run 20261230T121403Z-83069ff5, commit c0fd893f, current.*

## Faults and sensors

### E08: Artificial faults

Controlled faults injected into copies of held-out measured days. This measures sensitivity, not real-world fault accuracy.

**Share of 614 complete days flagged**

| Detector | 5% loss | 10% loss | 20% loss | 30% loss | 50% loss | complete shutdown | intermittent | meter reads 15% high | ground sensor stuck at zero | No fault |
|---|---|---|---|---|---|---|---|---|---|---|
| Shortfall against Ground sensors model | 9% | 14% | 25% | 58% | 100% | 100% | 75% | 1% |  | 6.0% |
| Shortfall against NASA POWER model | 2% | 3% | 3% | 5% | 18% | 100% | 16% | 1% |  | 2.0% |
| Shortfall against NSRDB model | 2% | 3% | 9% | 18% | 73% | 100% | 42% | 1% |  | 1.6% |
| Robust z-score | 1% | 1% | 1% | 2% | 12% | 100% | 12% | 1% |  | 0.7% |
| Worst three hours in a row | 2% | 3% | 6% | 23% | 96% | 100% | 78% | 0% |  | 1.8% |
| Isolation forest | 2% | 2% | 2% | 6% | 45% | 100% | 34% | 10% |  | 1.8% |
| Local outlier factor | 3% | 3% | 2% | 2% | 1% | 76% | 14% | 20% |  | 4.7% |
| Autoencoder | 2% | 2% | 2% | 2% | 2% | 89% | 68% | 5% |  | 2.4% |
| Self-supervised masked autoencoder | 2% | 2% | 1% | 1% | 4% | 99% | 81% | 4% |  | 2.1% |
| Ground sensor against satellite | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 100% | 0.3% |

Artificial faults. Every threshold allows 5% alarms on calibration days.

**A loss that grows by 1% a day**

| Detector | Median days to an alarm | Found within 40 days |
|---|---|---|
| Shortfall against Ground sensors model | 16 | 100% |
| Shortfall against NASA POWER model | 34 | 76% |
| Shortfall against NSRDB model | 22 | 98% |
| Robust z-score | over 40 | 47% |
| Worst three hours in a row | 27 | 97% |
| Isolation forest | 33 | 76% |
| Local outlier factor | over 40 | 5% |
| Autoencoder | over 40 | 0% |
| Self-supervised masked autoencoder | over 40 | 5% |

*Run 20261230T113551Z-cac81c5f, commit c0fd893f, reproduced.*

### E21: More fault detectors

More detectors on the same days, faults and alarm budget as experiment 8, plus delay for lasting faults.

**Share of 614 days flagged**

| Detector | 5% loss | 10% loss | 20% loss | 30% loss | 50% loss | complete shutdown | intermittent | No fault |
|---|---|---|---|---|---|---|---|---|
| Shortfall against Ground sensors model | 9% | 14% | 25% | 58% | 100% | 100% | 75% | 6.0% |
| Shortfall against NSRDB model | 2% | 3% | 9% | 18% | 73% | 100% | 42% | 1.6% |
| Isolation forest | 2% | 2% | 2% | 6% | 45% | 100% | 34% | 1.8% |
| One-class SVM | 1% | 1% | 1% | 1% | 6% | 100% | 69% | 1.3% |
| PCA reconstruction | 3% | 2% | 2% | 2% | 3% | 29% | 26% | 2.8% |
| Variational autoencoder | 3% | 2% | 2% | 2% | 3% | 96% | 86% | 3.3% |
| LSTM autoencoder | 3% | 2% | 2% | 2% | 5% | 100% | 87% | 3.3% |

**Quality for a 30% loss**

| Detector | Missed | ROC AUC | PR AUC, half the days faulty | Precision if 5% of days are faulty | F1 if 5% |
|---|---|---|---|---|---|
| Shortfall against Ground sensors model | 42% | 0.94 | 0.91 | 33% | 0.42 |
| Shortfall against NSRDB model | 82% | 0.90 | 0.86 | 37% | 0.25 |
| Isolation forest | 94% | 0.84 | 0.77 | 15% | 0.09 |
| One-class SVM | 99% | 0.79 | 0.70 | 6% | 0.02 |
| PCA reconstruction | 98% | 0.71 | 0.61 | 3% | 0.02 |
| Variational autoencoder | 98% | 0.75 | 0.62 | 3% | 0.02 |
| LSTM autoencoder | 98% | 0.80 | 0.67 | 4% | 0.03 |

**Days until a lasting loss is noticed**

| Loss | Rule | Median days | Found within 30 days |
|---|---|---|---|
| 5% | CUSUM on daily shortfall | over 30 | 22% |
| 5% | Three alarms in five days | over 30 | 5% |
| 10% | CUSUM on daily shortfall | over 30 | 49% |
| 10% | Three alarms in five days | over 30 | 8% |
| 20% | CUSUM on daily shortfall | 10 | 97% |
| 20% | Three alarms in five days | over 30 | 41% |
| 30% | CUSUM on daily shortfall | 6 | 100% |
| 30% | Three alarms in five days | 19 | 68% |

CUSUM raised a false alarm in 11% of 30-day stretches without a fault. Faults are artificial. Precision depends on how common faults are, which is unknown here; 5% is an example. Change points in the real record are places to look, not confirmed events.

*Run 20261230T114322Z-8cb70530, commit c0fd893f, current.*

### E22: One sensor missing

One ground input disappears. Compare filling it from past averages, from a satellite, or switching to the satellite model.

**2022, ground model**

| Situation | MAE kW | Change, kW |
|---|---|---|
| All sensors working | 37.7 | reference |
| Switch to the NSRDB model | 45.3 | +7.6 (+5.1 to +10.1) |
| Temperature lost, past averages | 38.9 | +1.2 (+0.6 to +1.9) |
| Temperature lost, satellite value | 37.4 | -0.3 (-0.6 to -0.0) |
| Wind lost, past averages | 37.9 | +0.2 (-0.3 to +0.6) |
| Wind lost, satellite value | 38.2 | +0.5 (+0.1 to +1.0) |
| Temperature and wind lost, past averages | 39.1 | +1.5 (+0.6 to +2.3) |
| Temperature and wind lost, satellite value | 37.8 | +0.2 (-0.4 to +0.7) |
| Irradiance lost, past averages | 85.6 | +47.9 (+36.2 to +57.9) |
| Irradiance lost, satellite value | 52.3 | +14.7 (+11.4 to +17.9) |

Values are removed artificially from complete hours, so the true answer is known.

**2023, ground model**

| Situation | MAE kW | Change, kW |
|---|---|---|
| All sensors working | 36.6 | reference |
| Switch to the NSRDB model | 45.7 | +9.1 (+6.4 to +11.6) |
| Temperature lost, past averages | 36.4 | -0.3 (-1.0 to +0.4) |
| Temperature lost, satellite value | 36.8 | +0.2 (-0.6 to +0.9) |
| Wind lost, past averages | 36.6 | -0.0 (-0.6 to +0.3) |
| Wind lost, satellite value | 37.0 | +0.3 (-0.1 to +0.7) |
| Temperature and wind lost, past averages | 36.3 | -0.3 (-1.3 to +0.5) |
| Temperature and wind lost, satellite value | 37.1 | +0.5 (-0.5 to +1.3) |
| Irradiance lost, past averages | 89.0 | +52.4 (+39.5 to +65.5) |
| Irradiance lost, satellite value | 49.9 | +13.3 (+9.5 to +16.9) |

Values are removed artificially from complete hours, so the true answer is known.

*Run 20261230T113603Z-6030b334, commit c0fd893f, current.*

### E23: A wrong ground sensor

A wrong ground sensor: how far does it mislead the ground model, is it noticed, and is it confused with lost generation?

**2022: a wrong sensor**

| Sensor | MAE kW | Bias kW | Change, kW | Days on which the satellite exposes it |
|---|---|---|---|---|
| Correct sensor | 37.7 | +0.1 | reference | 1% |
| Reads 2% low | 39.0 | -5.7 | +1.3 (+0.5 to +2.2) | 1% |
| Reads 5% low | 41.5 | -14.4 | +3.8 (+1.7 to +5.9) | 1% |
| Reads 10% low | 47.9 | -29.6 | +10.3 (+6.4 to +14.3) | 1% |
| Reads 20% low | 69.9 | -61.0 | +32.2 (+26.1 to +38.8) | 2% |
| Reads 10% high | 39.6 | +25.2 | +2.0 (-1.0 to +5.1) | 1% |
| Drifts down 1% a month | 42.3 | -17.7 | +4.7 (+1.5 to +7.9) | 1% |
| Noise of 10% | 43.9 | -2.7 | +6.3 (+5.2 to +7.3) | 1% |
| Stuck at the first morning value | 298.4 | -292.4 | +260.7 (+248.5 to +276.9) | 98% |

**2023: a wrong sensor**

| Sensor | MAE kW | Bias kW | Change, kW | Days on which the satellite exposes it |
|---|---|---|---|---|
| Correct sensor | 36.6 | -6.1 | reference | 0% |
| Reads 2% low | 38.8 | -11.6 | +2.2 (+1.1 to +3.1) | 0% |
| Reads 5% low | 43.0 | -20.1 | +6.4 (+3.9 to +8.6) | 0% |
| Reads 10% low | 51.7 | -34.7 | +15.0 (+10.1 to +19.4) | 1% |
| Reads 20% low | 74.4 | -65.4 | +37.8 (+28.7 to +45.7) | 1% |
| Reads 10% high | 36.0 | +17.9 | -0.6 (-4.6 to +3.4) | 1% |
| Drifts down 1% a month | 43.5 | -21.5 | +6.9 (+3.3 to +10.3) | 0% |
| Noise of 10% | 43.7 | -9.1 | +7.1 (+5.7 to +8.3) | 0% |
| Stuck at the first morning value | 296.7 | -293.6 | +260.1 (+240.7 to +278.1) | 98% |

**Is it the sensor or the plant? 2023**

| What really happened | Called normal | Called lost generation | Called sensor fault | Called both |
|---|---|---|---|---|
| Nothing wrong | 97% | 3% | 0% | 0% |
| Sensor reads 20% low | 96% | 3% | 0% | 1% |
| Sensor stuck at zero | 0% | 0% | 97% | 3% |
| Plant loses 30% | 75% | 25% | 0% | 0% |
| Plant loses 50% | 1% | 99% | 0% | 0% |
| Both: sensor 20% low, plant loses 50% | 1% | 98% | 0% | 1% |

The satellite is the witness for both the meter and the ground sensor. All errors are artificial.

*Run 20261230T121539Z-019b51d1, commit 8f087a4d, reproduced.*

### E37: Ground sensor outage and recovery

The ground sensor stops for a while. Error before, during and after when the system falls back to NSRDB, against waiting.

**Average over nine or fewer start dates in 2022**

| Outage | Sensor kept working, kW | Switch to NSRDB, kW | Past averages, kW | Energy error: sensor | NSRDB | Past averages |
|---|---|---|---|---|---|---|
| 7 days | 36.7 | 42.6 | 91.1 | 6.3% | 5.0% | 13.8% |
| 30 days | 39.3 | 44.8 | 87.8 | 4.2% | 5.0% | 11.0% |
| 90 days | 39.1 | 45.7 | 80.8 | 3.1% | 3.6% | 6.2% |

In the real record the sensor was mostly missing on 33 days in 8 gaps, the longest 16 days. Outages are simulated on hours for which the truth is known. The satellite model needs no recalibration when the sensor returns, because it never used the sensor.

*Run 20261230T113607Z-a2a68d89, commit c0fd893f, current.*

### E28: What is a ground sensor worth?

What is a ground sensor worth? Only its extra detection is counted. No market price is assumed: the result is a break-even cost.

**Yearly sensor cost at which both choices are equal, at 0.10 per kWh**

| Loss | Days to alarm, ground | Days to alarm, NSRDB | Extra lost kWh per event | 1 events a year | 3 events a year | 6 events a year |
|---|---|---|---|---|---|---|
| 10% loss | 7.2 | 36.1 | 12,824 | 1,282 | 3,847 | 7,694 |
| 20% loss | 4.1 | 11.4 | 6,483 | 648 | 1,945 | 3,890 |
| 30% loss | 1.7 | 5.4 | 4,925 | 493 | 1,478 | 2,955 |
| 50% loss | 1.0 | 1.4 | 801 | 80 | 240 | 481 |

Read as: if ground sensors cost more per year than this, satellites are cheaper for this kind of fault. Assumes one independent chance of an alarm per day (at most 90 days), repair at once after an alarm, and detection rates from artificial faults at this plant. It leaves out contracts, warranties and other uses of a sensor.

*Run 20261230T113616Z-5c21decf, commit c0fd893f, current.*

## Change over time

### E11: Long-term trend



**Change of weather-corrected output, % a year**

| Source | Year on year | 95% interval | Theil-Sen | Huber | Days |
|---|---|---|---|---|---|
| Ground sensors | +0.32 | -0.97 to +2.01 | +0.70 | +0.77 | 1524 |
| NASA POWER | +0.65 | -1.51 to +2.15 | +1.01 | +1.08 | 1574 |
| NSRDB | +0.42 | -1.34 to +2.16 | +0.75 | +0.85 | 1576 |

Soiling, cleaning, sensor drift and satellite algorithm changes all move this index. A trend here is not proof of module ageing. 2023 covers January to October.

*Run 20261230T113557Z-5be67b48, commit c0fd893f, current.*

### E14: Drift

Would a monitoring rule have asked for retraining? ADWIN on daily error, and feature shift against training.

**Drift**

| Check | Result |
|---|---|
| ADWIN alarms on daily error | none |
| Error in 2023 without retraining | 45.8 |
| Error in 2023 with 2021 added | 44.4 |
| Difference | -1.33 (-2.44 to -0.09) |

Suspected downtime is removed before this check, so it describes the plant while it runs.

*Run 20261230T113600Z-de569f52, commit c0fd893f, current.*

### E29: Retraining policies and drift

Would regular or alarm-driven retraining have helped? Each quarter from 2022 is predicted by a model that saw only earlier data.

**Error from 2022 to October 2023**

| Policy | MAE kW | Change, kW |
|---|---|---|
| Never retrained | 45.5 | reference |
| Every quarter, all past data | 43.6 | -1.89 (-2.86 to -0.77) |
| Every quarter, last 24 months | 43.3 | -2.17 (-4.30 to +0.27) |
| Every year, all past data | 43.9 | -1.59 (-2.52 to -0.49) |
| Only after an alarm | 45.3 | -0.16 (-0.50 to +0.25) |

Alarm-driven retraining happened 1 times. Suspected downtime is removed from the monitoring signal and from retraining data, so these alarms describe the plant when it runs. A real monitor would also have to notice downtime. No deployed model is replaced automatically: a challenger needs validation and a person's approval.

**By quarter**

| Quarter | Coverage of the 90% range | Ground sensor present in daylight |
|---|---|---|
| 2022-01 | 94.1% | 77.8% |
| 2022-04 | 92.3% | 88.4% |
| 2022-07 | 92.8% | 98.5% |
| 2022-10 | 91.0% | 92.7% |
| 2023-01 | 86.3% | 95.4% |
| 2023-04 | 93.6% | 99.0% |
| 2023-07 | 87.1% | 97.7% |
| 2023-10 | 95.2% | 95.4% |

**Shift of inputs against the same quarter of 2019 and 2020 (PSI)**

| Quarter | ghi_nsrdb | temp_nsrdb | wind_nsrdb | kc_nsrdb | poa_nsrdb |
|---|---|---|---|---|---|
| 2021-Q1 | 0.02 | 0.10 | 0.02 | 0.04 | 0.02 |
| 2021-Q2 | 0.03 | 0.16 | 0.05 | 0.28 | 0.05 |
| 2021-Q3 | 0.02 | 0.03 | 0.04 | 0.01 | 0.01 |
| 2021-Q4 | 0.06 | 0.29 | 0.02 | 0.18 | 0.06 |
| 2022-Q1 | 0.06 | 0.22 | 0.05 | 0.30 | 0.10 |
| 2022-Q2 | 0.01 | 0.02 | 0.22 | 0.03 | 0.01 |
| 2022-Q3 | 0.01 | 0.09 | 0.03 | 0.02 | 0.01 |
| 2022-Q4 | 0.01 | 0.09 | 0.09 | 0.03 | 0.01 |
| 2023-Q1 | 0.01 | 0.44 | 0.11 | 0.06 | 0.02 |
| 2023-Q2 | 0.00 | 0.15 | 0.13 | 0.02 | 0.00 |
| 2023-Q3 | 0.01 | 0.01 | 0.02 | 0.01 | 0.01 |
| 2023-Q4 | 0.14 | 0.76 | 0.18 | 0.02 | 0.15 |

Under 0.1 stable, over 0.25 a clear shift.

*Run 20261230T113841Z-92408c46, commit c0fd893f, current.*

## Other plants

### E30: A model from another plant

Does a model trained at one plant work at the other? Each plant is left out once.

**9068, Colorado, tracker**

| Model | 2022, % of AC limit | Against physics | 2023, % of AC limit | Against physics |
|---|---|---|---|---|
| Physics only | 10.58 | reference | 17.34 | reference |
| Trained at the other plant | 10.68 | +0.10 (-0.25 to +0.48) | 16.28 | -1.05 (-1.68 to -0.28) |
| Trained at this plant | 9.94 | -0.64 (-1.18 to -0.10) | 15.91 | -1.43 (-2.10 to -0.88) |
| Trained at both | 9.90 | -0.69 (-1.11 to -0.31) | 15.81 | -1.53 (-2.12 to -1.01) |

Two plants are enough to show that transfer can fail or work, not to estimate how it does in general.

**2107, California, fixed tilt**

| Model | 2022, % of AC limit | Against physics | 2023, % of AC limit | Against physics |
|---|---|---|---|---|
| Physics only | 10.58 | reference | 7.83 | reference |
| Trained at the other plant | 10.70 | +0.13 (-0.23 to +0.38) | 8.58 | +0.74 (+0.33 to +1.15) |
| Trained at this plant | 9.26 | -1.32 (-2.02 to -0.68) | 8.01 | +0.17 (-0.70 to +1.03) |
| Trained at both | 9.45 | -1.13 (-1.70 to -0.58) | 7.77 | -0.06 (-0.84 to +0.67) |

Two plants are enough to show that transfer can fail or work, not to estimate how it does in general.

*Run 20261230T113638Z-51915799, commit c0fd893f, current.*

### E31: How many own days are needed?

How many days of its own data does a plant need? The last days before 2021 are used, as if metering had just begun.

**9068, Colorado, tracker, 2023, error in % of AC limit**

| Own days | Physics only | Other plant only | Own days only | Both, own days count more | Other plant, rescaled with own days |
|---|---|---|---|---|---|
| 0 | 17.34 | 16.26 | 17.34 | 16.26 | 16.26 |
| 7 | 17.34 | 16.26 | 19.58 | 16.46 | 22.22 |
| 30 | 17.34 | 16.26 | 17.77 | 16.21 | 17.82 |
| 90 | 17.34 | 16.26 | 17.58 | 15.98 | 16.29 |
| 365 | 17.34 | 16.26 | 16.42 | 15.94 | 16.27 |
| 730 | 17.34 | 16.26 | 15.89 | 15.79 | 16.36 |

With no own days, 'Own days only' is physics.

**2107, California, fixed tilt, 2023, error in % of AC limit**

| Own days | Physics only | Other plant only | Own days only | Both, own days count more | Other plant, rescaled with own days |
|---|---|---|---|---|---|
| 0 | 7.83 | 8.58 | 7.83 | 8.58 | 8.58 |
| 7 | 7.83 | 8.58 | 9.44 | 8.42 | 12.06 |
| 30 | 7.83 | 8.58 | 8.76 | 8.36 | 9.37 |
| 90 | 7.83 | 8.58 | 10.29 | 8.60 | 9.56 |
| 365 | 7.83 | 8.58 | 8.38 | 8.03 | 8.99 |
| 730 | 7.83 | 8.58 | 8.03 | 7.78 | 8.93 |

With no own days, 'Own days only' is physics.

*Run 20261230T120322Z-215ec4e5, commit c0fd893f, current.*

### E32: Learning together without sharing hours

Two real plants train one network without sharing hours: only weights and input averages leave a plant.

**2107, California, fixed tilt**

| Training | 2022, % of AC limit | 2023, % of AC limit | Against local, 2023 |
|---|---|---|---|
| Physics only | 10.58 | 7.83 | -0.08 (-0.88 to +0.74) |
| Local only | 9.47 | 7.92 | reference |
| Federated | 9.72 | 7.74 | -0.17 (-0.46 to +0.11) |
| Centralized (all hours pooled) | 9.66 | 7.87 | -0.05 (-0.31 to +0.22) |

40 rounds, 0.96 MB of weights exchanged, against 0.9 MB if all hours were shared once. The two clients are two real plants. The exchange is simulated on one computer; no network or encryption is involved. Federated averaging with equal local epochs, weighted by training hours.

**9068, Colorado, tracker**

| Training | 2022, % of AC limit | 2023, % of AC limit | Against local, 2023 |
|---|---|---|---|
| Physics only | 10.58 | 17.34 | +1.56 (+1.01 to +2.14) |
| Local only | 9.99 | 15.77 | reference |
| Federated | 10.11 | 15.57 | -0.21 (-0.44 to +0.07) |
| Centralized (all hours pooled) | 9.91 | 15.60 | -0.17 (-0.32 to -0.03) |

40 rounds, 0.96 MB of weights exchanged, against 0.9 MB if all hours were shared once. The two clients are two real plants. The exchange is simulated on one computer; no network or encryption is involved. Federated averaging with equal local epochs, weighted by training hours.

*Run 20261230T120233Z-a8017ee4, commit c0fd893f, current.*

### E33: Inverters checking each other

Can the other inverter modules expose a weak one? The graph is inferred from similarity; the real wiring is not published.

**Weak inverter module found**

| Method | 5% loss | 10% loss | 20% loss | 30% loss | 50% loss | False alarms | Right module named, 20% |
|---|---|---|---|---|---|---|---|
| Median of the other modules | 84% | 95% | 98% | 98% | 98% | 13.6% | 92% |
| Graph convolution, inferred graph | 95% | 96% | 97% | 99% | 100% | 12.8% | 93% |
| Graph attention, all modules | 90% | 96% | 97% | 98% | 99% | 13.2% | 93% |

Plant 9068, eight real inverter modules. One random module per day is reduced on a copy. The graph is a statistical one built from training correlations; it is not the electrical wiring. A 20% loss of one module is only 2.5% of the plant, which plant-level monitoring cannot see.

*Run 20261230T113621Z-98f7d291, commit c0fd893f, current.*

## Needs records

### E34: Maintenance effect (placebo test only)

No maintenance dates are published for this plant, so no effect can be estimated. What can be tested is how often the method raises a false effect.

**Status**

|  |  |
|---|---|
| Missing | Dated cleaning, repair or replacement records for the plant. |
| Random dates tested | 200 |
| False effects | 23% (5% expected) |

The placebo test uses random dates on which nothing is known to have happened. If far more than 5% look like effects, a single before-and-after comparison must not be trusted at this plant without a control.

*Run 20261230T113616Z-e0564617, commit c0fd893f, current.*

### E35: Equipment lifetime (needs records)



**Status**

|  |  |
|---|---|
| Missing | Equipment identifiers with commissioning, failure or replacement dates, and which units still work. |
| Implemented and tested | Kaplan-Meier with 95% bands |
| Implemented and tested | Weibull maximum likelihood with censoring |
| Implemented and tested | Cox proportional hazards when there are at least ten failures per variable |

A falling power trend is not a lifetime. No remaining useful life is stated for this plant.

*Run 20261230T113616Z-58d498a4, commit c0fd893f, current.*

## Checks

### missingness: Are gaps random?

Are the hours without a ground sensor different? Compares satellites and meter in kept and dropped daylight hours.

**Daylight hours kept and dropped, 2019 to 2022**

|  | Hours | NSRDB sunlight, W/m² | Output, kW | Suspected downtime |
|---|---|---|---|---|
| kept | 16,760 | 509 | 319 | 0.4% |
| dropped | 1,013 | 399 | 150 | 15.4% |

*Run 20261230T113601Z-99534dc3, commit c0fd893f, current.*

### timing: Meaning of the time labels

Sensitivity to the meter's label convention: interval start (assumed) against interval end.

**Physics error by meaning of the time label, kW**

| Assumption | Ground sensors | NASA POWER | NSRDB |
|---|---|---|---|
| interval start (used) | 39.1 | 54.5 | 47.6 |
| interval end | 59.5 | 64.4 | 56.7 |

*Run 20261230T113601Z-f2c2fd07, commit c0fd893f, current.*
