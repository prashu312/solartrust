# AI models

Scores are in [RESULTS.md](RESULTS.md), written from the stored experiments, so this document does not repeat them. Short cards for the models in use: [MODEL_CARDS.md](MODEL_CARDS.md).

## Estimating power from weather

Every model is trained once for each source and never sees another source or anything derived from the meter.

**Inputs.** Irradiance of the source, its temperature and wind, sun height and direction, clearness, sine and cosine of season and hour. Hybrid models also get the source's physics estimate and plane irradiance. **Output.** Mean AC power of the hour, limited to 0…706 kW.

**Training.** Daylight hours of 2019 and 2020 with every source complete. Hours in which the meter is near zero while the sun is over 15° high are left out; no weather source is involved in that rule. January to June 2021 is for choosing and early stopping. Seeds 20240611, 1, 2, 3 and 4.

| Model | How it works | Settings | Explained by | Profile |
|---|---|---|---|---|
| Physics | pvlib equations, no fitting | Plant data | Physical steps, exact | Standard |
| Linear, ridge, elastic net | Weighted sum | α = 1; elastic α = 0.001 | Coefficients, exact | Standard |
| Support vector regression | Kernel fit with an error tube | C = 3, ε = 0.04 | Sampled Shapley values | Standard |
| Random forest, extra trees | Average of 200 trees | leaf ≥ 5 | Sampled Shapley values | Standard |
| Histogram boosting | 300 boosted trees on binned inputs | 31 leaves, rate 0.05 | Sampled Shapley values | Standard |
| XGBoost | 400 boosted trees | depth 5, rate 0.04, λ = 2 | TreeSHAP, exact | Standard |
| LightGBM, CatBoost | Boosted trees, leaf-wise or symmetric | 400 trees, 31 leaves; 500 trees, depth 6 | TreeSHAP, exact | Research |
| Neural network | Two layers of 64, SiLU, AdamW | up to 80 epochs, patience 12 | Integrated gradients | Research |
| Physics + ridge, forest, XGBoost, LightGBM, neural | The model learns only `measured − physics` | see `zoo.py` | as above | as above |
| Physics-regularized network | Network with four extra loss terms | weights 0.1, 1, 1, 0.1 | Integrated gradients | Research |

The pages use **physics + XGBoost**. It was fixed before testing for its exact explanations and small install, not because it scored best.

**Any of them can be activated.** Forecasts, explanations and pages work with each one; `test_01_…` trains, activates, forecasts, explains and rolls back for every type. Sampled Shapley values add up exactly, but their split between inputs is an estimate, and the page says so.

*Not a PINN:* the regularized network adds soft penalties. It does not solve a differential equation. Experiment 24 switches each penalty on and off.

## Combining models and sources (experiments 17 and 25)

Simple average; weights from validation error; stacking with non-negative weights fitted on chronological out-of-fold predictions; choosing by sky condition; pulling towards physics when members disagree. NASA and NSRDB are combined as an average, a weighted average and one model with both inputs.

## Uncertainty (experiments 10 and 26)

Split conformal by output level (used by the pages), one-width conformal, conformal on the last 90 days, quantile boosting, quantile boosting with conformal correction, five networks, and dropout. Levels 80, 90 and 95%. Coverage is guaranteed only if later hours behave like the calibration hours, so it is measured.

## Forecasting (experiments 13 and 19)

| Model | Design |
|---|---|
| Persistence, same hour yesterday, same hour last week | References. A missing reading stays missing |
| XGBoost | Recent output, sun position, cloudless output; one model for all leads |
| LSTM, GRU | One layer, width 48, 48 hours of history |
| Temporal convolution | Four causal layers, dilations 1, 2, 4, 8 |
| Temporal transformer (small) | Two encoder layers, four heads |
| Temporal Fusion Transformer | Static context (plant size, tilt, latitude), variable selection, LSTM encoder and decoder, static enrichment, interpretable attention that sees only earlier hours, 10/50/90% outputs. Width 16 |

All networks predict a share of cloudless output for 1 to 168 hours. With one plant, the static inputs are constants. These networks are **research models**: they were never trained on issued weather forecasts, which are not archived for this site, so the forecasting page offers only physics and the active estimation model fed with today's Open-Meteo forecast.

## Fault detection (experiments 8, 21 and 23)

Daily shortfall against each source, robust z-score, worst three hours, isolation forest, local outlier factor, one-class SVM, PCA reconstruction, dense, masked, variational and LSTM autoencoders, and CUSUM for lasting losses. All daily detectors may alarm on 5% of calibration days. Experiment 23 also decides between a sensor fault and lost generation, with the satellite as witness for both.

## Self-supervised learning (experiment 20)

A network learns to fill in hidden weather inputs, without any meter value, and is then tuned with 1% to 100% of the labelled days. Rows with real gaps are removed before anything is hidden.

## Drift and retraining (experiments 14 and 29)

ADWIN, CUSUM, Page–Hinkley, population stability index, range coverage and sensor availability by quarter. Five retraining policies are compared, each using only earlier data. No deployed model is replaced automatically.

## Other plants (experiments 30 to 33)

Models trained at one plant and used at the other; transfer with 0 to 730 own days; federated averaging between two real plants (the exchange is simulated on one computer); and inverter modules checking each other through one round of message passing on a graph inferred from similarity.

## Search for settings

Optuna with TPE and early stopping of poor trials. Goals: average error, RMSE, or error and training time together. Quick (15 trials), standard (50) and publication (200) profiles. Only training and validation data are used.

## Model files

`var/models/`, each with a SHA-256 and its frozen recipe in the database. A changed file is refused. Activating an older version is a rollback.
