# Research protocol, version 2

Written on 26 December 2026 and committed before any measurement after 31 October 2023 was downloaded or opened. Version 1 is kept in [history/PROTOCOL_V1.md](history/PROTOCOL_V1.md), its results in `data/research/history/protocol-v1/`.

**This repository starts from a single commit.** The earlier history, in which this protocol was committed before the new data was downloaded, is not included, so the order cannot be checked here. Commit numbers in the results refer to that earlier history.

A local Git commit records the order of events but is not an independent timestamp. Someone who does not trust the author should not treat it as proof of preregistration.

## Why there is a second version

An independent audit found that version 1 mixed single-seed and multi-seed quantities, resampled observed days instead of calendar days, used NSRDB to decide which hours were clean for every source, and called January to October 2023 "unseen". Those months have now been examined several times. They are called the **retrospective holdout** from here on.

## Periods (half-open, plant-local dates)

| Name | From | To | Use |
|---|---|---|---|
| Training | 2019-01-01 | 2021-01-01 | Parameters |
| Validation | 2021-01-01 | 2021-07-01 | Model choice, early stopping |
| Calibration | 2021-07-01 | 2022-01-01 | Ranges and alarm thresholds |
| Test | 2022-01-01 | 2023-01-01 | Retrospective |
| Holdout | 2023-01-01 | 2023-11-01 | Retrospective, previously examined |
| **Blind** | **2024-01-01** | **2026-01-01**, or the last date published | **Confirmatory. Not opened when this was written** |

## Confirmatory question (one)

*Is the NSRDB-only system non-inferior to the ground-sensor system on the blind period?*

- **Systems**, unchanged from version 1: ground sensors with physics + random forest residual; NSRDB with the physics-regularized network. NASA POWER with the physics-regularized network is tested second, only if NSRDB passes (fixed sequence, so no further correction is needed).
- **Hours**: daylight hours in which the meter and all three sources are complete. Suspected downtime stays in.
- **Estimand**: expected absolute error over random seeds 20240611, 1, 2, 3, 4. For each hour the loss is the mean of the five absolute errors.
- **Statistic**: satellite loss minus ground loss.
- **Interval**: two-sided 95%, paired moving-block bootstrap over true calendar days, 7-day blocks, 2,000 resamples, seed 20240611. Missing calendar days stay in their blocks with no weight.
- **Margin**: 14.12 kW, 2% of the 706 kW AC limit, as in version 1.
- **Decision**: non-inferior if the upper limit is below the margin.
- **Minimum data**: 1,000 matched hours in at least 6 calendar months. With less, the answer is "insufficient data".
- The models are trained on 2019 and 2020 only and are not refitted, tuned or replaced after the blind data is opened.

If the published blind files use a different sensor, unit or label convention, the difference is reported. Hours that cannot be interpreted are excluded by a rule written down before scores are computed, and results with and without the rule are shown.

## Source-neutral cleaning

Rows used for training, validation and calibration must not look like an outage. Version 1 decided this with NSRDB physics. Version 2 uses **the meter and the sun's position only**: an hour is suspected downtime if output is at most 0.5% of the AC limit while the sun is more than 15° high at the middle of the hour. No weather source is involved. Experiment 15 repeats the main results with the version 1 rule, with a two-of-three-sources rule and with no rule.

## Estimands that are never mixed

1. **Single seed**: seed 20240611 only.
2. **Expected over seeds** (primary): mean loss per hour over the five seeds.
3. **Ensemble**: loss of the averaged prediction. This is a different system.

Intervals cover variation over time. A second interval that also resamples seeds is reported separately.

## Cohorts

Matched daylight hours are primary for hourly error. **Daily energy uses only complete days.** Days with at least 90% and 80% coverage, and hours without provider-filled NSRDB samples, are sensitivity cohorts.

## Exploratory

Everything else, including all model comparisons, is exploratory. Families of comparisons use Holm's correction. Block lengths of 3, 7, 14 and 28 days, and margins of 0.5, 1, 2, 3 and 5% of the AC limit, are sensitivity analyses. 2% stays primary whatever they show.

## Second plant

PVDAQ systems 9068 and 2105 may be used for transfer experiments. Their measurements had also not been opened when this was written. These experiments are exploratory.

## Changes after this commit

**1. Reading the 2024 and 2025 files, written before any model was scored on them.** Only headers, time labels and sampling had been looked at. The provider changed the format: sensor files from 2025 are labelled in UTC, the 2025 meter file does not say, and irradiance changes from 5 to 15 minutes. The files overlap from February to November 2024. The rules are:

- Hours covered by the 2024 files use those files, which follow the convention of 2019 to 2023. Later hours use the 2025 files.
- The time label of the 2025 meter file (plant time or UTC) is decided by which one reproduces the same readings in the overlap. No weather and no model is involved.
- On a day with 5-minute irradiance a complete hour needs 12 readings; on a day with only 15-minute irradiance it needs 4. Results are also shown separately for the two sampling regimes.
- Units are checked in the overlap. If they differ, they are converted by the exact unit factor, never by a fitted factor.
