# Model cards

For the models that are used for something. Every other model is listed in [AI_MODELS.md](AI_MODELS.md) with scores in [RESULTS.md](RESULTS.md). Errors are mean absolute errors in kW over daylight hours, averaged over five seeds.

## Physics + XGBoost residual

**Role.** Used by the pages.  
**Use.** Hourly AC power of **PVDAQ system 2107** or a plant for which you train it again. Not for billing, safety, or proof of a fault. Not for other plants without training: transfer worked in one direction and failed in the other.  
**Data.** 2019 and 2020 for training, January to June 2021 for stopping and choice, July to December 2021 for ranges. Hours that look like an outage are removed by a rule that uses only the meter and the sun.  
**Explained by.** TreeSHAP, exact.

| Source | Validation | 2022 | 2023 | Blind 2024–2025 | Blind bias |
|---|---|---|---|---|---|
| Ground sensors | 31.3 | 37.7 | 36.6 | 33.5 | +2.8 |
| NASA POWER | 46.9 | 54.2 | 57.3 | 53.9 | +2.5 |
| NSRDB | 39.3 | 45.3 | 45.7 | 42.6 | +3.9 |

**Limits.** Cannot predict well outside the weather it has seen. Slightly behind the best models with satellites.

## Physics + random forest residual

**Role.** Ground system of the main question.  
**Use.** Hourly AC power of **PVDAQ system 2107** or a plant for which you train it again. Not for billing, safety, or proof of a fault. Not for other plants without training: transfer worked in one direction and failed in the other.  
**Data.** 2019 and 2020 for training, January to June 2021 for stopping and choice, July to December 2021 for ranges. Hours that look like an outage are removed by a rule that uses only the meter and the sun.  
**Explained by.** Sampled Shapley values, approximate.

| Source | Validation | 2022 | 2023 | Blind 2024–2025 | Blind bias |
|---|---|---|---|---|---|
| Ground sensors | 30.7 | 36.4 | 35.1 | 32.9 | +3.5 |

**Limits.** About 22 MB. Averages extremes.

## Physics-regularized neural network

**Role.** Satellite systems of the main question.  
**Use.** Hourly AC power of **PVDAQ system 2107** or a plant for which you train it again. Not for billing, safety, or proof of a fault. Not for other plants without training: transfer worked in one direction and failed in the other.  
**Data.** 2019 and 2020 for training, January to June 2021 for stopping and choice, July to December 2021 for ranges. Hours that look like an outage are removed by a rule that uses only the meter and the sun.  
**Explained by.** Integrated gradients.

| Source | Validation | 2022 | 2023 | Blind 2024–2025 | Blind bias |
|---|---|---|---|---|---|
| NASA POWER | 44.1 | 53.8 | 56.0 | 53.2 | +5.8 |
| NSRDB | 37.9 | 45.7 | 43.3 | 41.7 | +10.1 |

**Limits.** Result depends on the random start (up to about 1 kW). Of four penalties only closeness to physics helps. Needs PyTorch.

## Physics only

**Role.** Reference, and forecast mode without any training.  
**Limits.** Too high with satellites, by about 43 kW on average with NSRDB on blind data.

## Temporal Fusion Transformer

**Role.** Research on forecasting only; the program refuses to activate it.  
**Why.** It was trained on past satellite values, not on issued weather forecasts, and does not beat simple methods below seven days.

## Fairness, energy and misuse

No personal data is used. Training a model takes seconds on a laptop. The main risk is trust: an incident must be inspected before anyone is blamed or paid.
