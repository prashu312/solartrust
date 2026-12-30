# Satellite irradiance as a substitute for ground sensors in photovoltaic performance assessment: a frozen-protocol study of one utility meter

> **Replaced.** This is version 1, kept for comparison. An audit found errors in its statistics ([REMEDIATION_TRACKER.md](../REMEDIATION_TRACKER.md)). Current: [RESEARCH_PAPER_DRAFT.md](../RESEARCH_PAPER_DRAFT.md).


**Keywords:** photovoltaic monitoring, satellite irradiance, NASA POWER, NSRDB, residual learning, physics-regularized learning, conformal prediction, non-inferiority

## Abstract

On-site irradiance sensors are the usual basis for judging photovoltaic output, but they add cost and fail. We ask how much accuracy is lost when they are replaced by NASA POWER or NSRDB. Using 892.8 kWp PVDAQ system 2107, we estimate hourly AC power from each source with identical physics and eleven models, trained on 2019–2020 and chosen on 2021. The analysis plan was frozen before scoring a retrospective year (2022) and an unseen period (January–October 2023, 3,714 paired daylight hours). The NSRDB model's mean absolute error was 44.5 kW against 34.9 kW for the ground model: 9.6 kW more (95% interval 6.5 to 12.6), inside a preset margin of 14.1 kW. NASA POWER's extra 21.3 kW (16.8 to 26.0) was not. For artificial 30% midday losses at an equal alarm budget, daily shortfall rules flagged 56% of days with ground sensors, 33% with NSRDB and 15% with NASA POWER. Adding physics to XGBoost lowered error for all three sources in 2023. On satellite inputs, however, learning did not beat plain physics with statistical certainty. The study covers one plant and has no labelled faults.

## 1. Introduction

An expected value of output turns a meter reading into a judgement. With an irradiance sensor in the plane of the panels the expectation is straightforward; without one it must come from remote sensing. Satellite products are free and do not break at the site, but they average over kilometres and give horizontal irradiance that must be tilted.

## 2. Literature review

Monitoring from satellite data is not new. Drews et al. [1] combined satellite irradiance with system simulation to detect failures of grid-connected systems remotely. Van Gompel et al. [2] trained recurrent networks on satellite weather data for fault diagnosis. Taghezouit et al. [3] review model-based detection. The NSRDB [4] and the CERES SYN product [5] behind NASA POWER irradiance describe how the inputs used here are made; MERRA-2 [6] supplies the weather in both.

The physics follows established work: solar position [7], diffuse fraction [8], transposition and sky models [9], module temperature [10], implemented in pvlib [11]. For learning we use random forests [12] and XGBoost [13], explained with TreeSHAP [14], [15]. Physics-informed learning [16] usually builds a differential equation into the loss; our network only adds soft penalties, so we call it *physics-regularized*. Recent work also studies hybrid photovoltaic forecasting [17]. Conformal prediction [18] gives ranges without assuming a distribution. Forecast skill is judged against simple references [19], [20]. Trend methods follow Jordan et al. [21], with published degradation rates in [22].

We searched OpenAlex by topic and read titles and records. This is not a systematic review.

## 3. Research gap and contribution

We make a narrow claim. The individual methods exist. What this project adds is their combination in one open, repeatable test:

1. two satellite products and ground sensors compared through **identical physics, hours and models** on revenue-meter data;
2. an explicit **non-inferiority margin** [23] instead of "no significant difference";
3. a **frozen protocol** with a period that was not opened before;
4. the effect measured on fault detection, uncertainty and degradation, not only on error;
5. software in which anyone can repeat each result from checksummed inputs.

We did not find these together in the work we looked at, but a systematic search would be needed to claim priority.

## 4. Questions and hypotheses

| | Question | Hypothesis | Outcome |
|---|---|---|---|
| H1 | Which satellite source is closer to the ground sensor? | NSRDB | **Supported.** 57.1 against 65.8 W/m²; difference 8.7 (6.4 to 11.0) |
| H2 | Can a satellite model stay within 2% of the AC limit of the ground model? | Yes | **NSRDB supported, NASA rejected** |
| H3 | Does adding physics improve machine learning? | Yes | **Supported for XGBoost and ridge** in 2023; random forest only with ground data |
| H4 | Do physics penalties improve a neural network? | Yes | **Not supported.** All 2023 intervals include zero |
| H5 | Does learning beat plain physics? | Yes | **Ground: supported. Satellites, 2023: not certain** |
| H6 | Are 90% ranges reliable on later years? | Yes | **Mostly.** 90.0%, 88.2% and 89.6% in 2023 |

## 5. Method

**Data.** Hourly AC power from a revenue-grade meter; plane irradiance, temperature and wind from site sensors; NASA POWER; NSRDB v4. An hour counts only if all four meter readings and twelve irradiance readings exist. Nothing is interpolated. The supplied package was rebuilt from original files and agreed in every hour ([validation report](../DATA_VALIDATION_REPORT.md)).

**Physics.** Ground irradiance is used as measured. NASA GHI is split with the Erbs model; NSRDB supplies its own components. Both are tilted with the Hay–Davies model in ten-minute steps. Power includes cell temperature, 9.6% losses and an inverter curve capped at 706 kW. The cap is the highest plausible reading of 2017–2018, before the study. Equations: [MATHEMATICS.md](../MATHEMATICS.md).

**Models.** Physics; linear, ridge, support vector, random forest, XGBoost and neural models that predict power directly; ridge, forest and XGBoost models of the physics residual; a physics-regularized network. A model never receives another source's data or anything derived from the meter; the program refuses such inputs. Settings: [AI_MODELS.md](../AI_MODELS.md).

**Periods.** Train 2019–2020, validate January–June 2021, calibrate July–December 2021, test 2022, unseen January–October 2023. Suspected downtime is removed from training, validation and calibration, and kept in tests.

**Metrics.** Mean absolute error (primary), RMSE, bias, R², and NRMSE = RMSE ÷ 706 kW. Percentage error is not used because it explodes near zero.

**Statistics.** Paired differences with a moving-block bootstrap [24], 7-day blocks, 2,000 resamples. The satellite is "good enough" when the upper 95% limit of its extra error is below 14.12 kW. Many comparisons are shown without correction, so single results near the edge need caution.

**Changes after freezing.** Two experiments were rerun after design errors were found. [PROTOCOL.md](PROTOCOL_V1.md) records both, including that test scores had been seen.

## 6. Results

All tables are in [RESULTS.md](RESULTS_V1.md).

![Extra error against the margin](figures/substitution.svg)

**Substitution.** The result is the same in both years: NSRDB inside the margin, NASA POWER outside.

**Source of the error.** Replacing only the weather changed physics error by 1 to 3 kW. Replacing irradiance changed it by 11 to 18 kW. Irradiance is what matters.

![Model error](figures/models.svg)

**Learning.** The best ground model improved on physics by 6.6 kW (3.6 to 9.4). For NSRDB the improvement of about 4 to 5 kW has an interval that includes zero. Much of the gain is removal of bias: +36.1 kW for NSRDB physics, close to −2 kW after learning.

**Clouds.** With NASA data the error under cloud was 68.7 kW, against 13.7 kW with the ground sensor. Under clear sky the gap was 51.8 against 38.3.

![Fault injection](figures/faults.svg)

**Fault detection.** A 50% loss was flagged on 97% of days with NSRDB and 100% with ground sensors. Losses of 10% were rarely flagged by any source. Autoencoders and the local outlier factor were weakest.

**Filled samples.** Leaving out filled NSRDB hours when training did not help. Errors on filled hours cannot be blamed on filling alone, because the ground model also behaves differently on them.

**Trend.** Year-on-year change was +0.43 to +0.65% a year with intervals including zero. No degradation is shown. Published rates are near −0.5% a year [22], which these intervals also cannot exclude.

**Forecasts.** Without future weather, XGBoost was best a day ahead (77.7 kW against 85.8 for "same as yesterday"). For the next hour, nothing beat persistence (28.1 kW).

## 7. Discussion

NSRDB can support energy accounting and detection of large losses at this plant. It is weaker for moderate losses and under broken cloud. Satellites have one advantage that error figures hide: during suspected downtime the site sensor reported in 58% of daylight hours, the satellites in all of them. A cheap, practical design may keep one ground sensor and use satellites as an independent check on it.

The margin decides the answer. At 1% of the AC limit (7.1 kW) NSRDB would fail. The margin should come from the decision being made, not from this document.

## 8. Limitations and threats to validity

- **One plant, one climate.** Dry California summers favour satellites.
- **2022 is not fully independent.** An earlier version of this project had inspected it at half-hour resolution. Only 2023 was unseen.
- **The margin was chosen after validation results were visible,** though before test results.
- **The ground sensor is a reference, not the truth.** It has no published calibration.
- **Data is not missing at random.** Hours left out were dimmer and held more downtime (19% against 1%).
- **Artificial faults** are simple reductions. Real faults differ, so detection rates do not transfer.
- **Assumptions:** losses, albedo and AC limit. The start-of-interval time label was chosen because it fits far better (39.0 against 59.4 kW).
- Paired intervals use one random seed; tables average three.

## 9. Future work

Repeat the frozen protocol on more plants and climates, with calibrated sensors, maintenance logs and archived forecasts. Test one-sensor-plus-satellite designs and measure what each missed fault costs.

## References

Each entry was checked against the OpenAlex or DOI registry record on 26 December 2026. Years are those of the registry (often first online).

1. A. Drews, A. de Keizer, H. G. Beyer et al. (2006). Monitoring and remote failure detection of grid-connected PV systems based on satellite observations. *Solar Energy* 81(4), 548–564. doi:10.1016/j.solener.2006.06.019
2. J. Van Gompel, D. Spina, C. Develder (2021). Satellite based fault diagnosis of photovoltaic systems using recurrent neural networks. *Applied Energy* 305, 117874. doi:10.1016/j.apenergy.2021.117874
3. B. Taghezouit, F. Harrou, Y. Sun et al. (2024). Model-based fault detection in photovoltaic systems: A comprehensive review and avenues for enhancement. *Results in Engineering* 21, 101835. doi:10.1016/j.rineng.2024.101835
4. M. Sengupta, Y. Xie, A. Lopez et al. (2018). The National Solar Radiation Data Base (NSRDB). *Renewable and Sustainable Energy Reviews* 89, 51–60. doi:10.1016/j.rser.2018.03.003
5. D. R. Doelling, N. G. Loeb, D. F. Keyes et al. (2013). Geostationary Enhanced Temporal Interpolation for CERES Flux Products. *Journal of Atmospheric and Oceanic Technology* 30(6), 1072–1090. doi:10.1175/JTECH-D-12-00136.1
6. R. Gelaro, W. McCarty, M. J. Suárez et al. (2017). The Modern-Era Retrospective Analysis for Research and Applications, Version 2 (MERRA-2). *Journal of Climate* 30(14), 5419–5454. doi:10.1175/JCLI-D-16-0758.1
7. I. Reda, A. Andreas (2003). Solar position algorithm for solar radiation applications. *Solar Energy* 76(5), 577–589. doi:10.1016/j.solener.2003.12.003
8. D. G. Erbs, S. A. Klein, J. A. Duffie (1982). Estimation of the diffuse radiation fraction for hourly, daily and monthly-average global radiation. *Solar Energy* 28(4), 293–302. doi:10.1016/0038-092X(82)90302-4
9. R. Perez, P. Ineichen, R. Seals et al. (1990). Modeling daylight availability and irradiance components from direct and global irradiance. *Solar Energy* 44(5), 271–289. doi:10.1016/0038-092X(90)90055-H
10. D. Faiman (2008). Assessing the outdoor operating temperature of photovoltaic modules. *Progress in Photovoltaics* 16(4), 307–315. doi:10.1002/pip.813
11. K. S. Anderson, C. W. Hansen, W. F. Holmgren et al. (2023). pvlib python: 2023 project update. *Journal of Open Source Software* 8(92), 5994. doi:10.21105/joss.05994
12. L. Breiman (2001). Random Forests. *Machine Learning* 45(1), 5–32. doi:10.1023/A:1010933404324
13. T. Chen, C. Guestrin (2016). XGBoost: A Scalable Tree Boosting System. *KDD*, 785–794. doi:10.1145/2939672.2939785
14. S. M. Lundberg, S.-I. Lee (2017). A Unified Approach to Interpreting Model Predictions. *NeurIPS* 30. doi:10.48550/arXiv.1705.07874
15. S. M. Lundberg, G. Erion, H. Chen et al. (2020). From local explanations to global understanding with explainable AI for trees. *Nature Machine Intelligence* 2(1), 56–67. doi:10.1038/s42256-019-0138-9
16. M. Raissi, P. Perdikaris, G. E. Karniadakis (2018). Physics-informed neural networks. *Journal of Computational Physics* 378, 686–707. doi:10.1016/j.jcp.2018.10.045
17. L. de Oliveira Santos, T. AlSkaif, P. C. Marques de Carvalho (2026). Hybrid photovoltaic power forecasting by combining physical and machine learning models. *Solar Energy* 317, 114951. doi:10.1016/j.solener.2026.114951
18. A. N. Angelopoulos, S. Bates (2023). Conformal Prediction: A Gentle Introduction. *Foundations and Trends in Machine Learning* 16(4), 494–591. doi:10.1561/2200000101
19. J. Antonanzas, N. Osorio, R. Escobar et al. (2016). Review of photovoltaic power forecasting. *Solar Energy* 136, 78–111. doi:10.1016/j.solener.2016.06.069
20. D. Yang, S. Alessandrini, J. Antonanzas et al. (2020). Verification of deterministic solar forecasts. *Solar Energy* 210, 20–37. doi:10.1016/j.solener.2020.04.019
21. D. C. Jordan, C. Deline, S. Kurtz et al. (2017). Robust PV Degradation Methodology and Application. *IEEE Journal of Photovoltaics* 8(2), 525–531. doi:10.1109/JPHOTOV.2017.2779779
22. D. C. Jordan, S. Kurtz (2011). Photovoltaic Degradation Rates—an Analytical Review. *Progress in Photovoltaics* 21(1), 12–29. doi:10.1002/pip.1182
23. G. Piaggio, D. R. Elbourne, S. Pocock et al. (2012). Reporting of Noninferiority and Equivalence Randomized Trials. *JAMA* 308(24), 2594–2604. doi:10.1001/jama.2012.87802
24. H. R. Künsch (1989). The Jackknife and the Bootstrap for General Stationary Observations. *Annals of Statistics* 17(3), 1217–1241. doi:10.1214/aos/1176347265
25. C. Deline, K. Perry, M. Deceglie et al. (2021). Photovoltaic Data Acquisition (PVDAQ) Public Datasets. doi:10.25984/1846021

Methods used in the software: isolation forest (Liu, Ting, Zhou 2008, doi:10.1109/ICDM.2008.17); local outlier factor (Breunig et al. 2000, doi:10.1145/335191.335388); ADWIN (Bifet, Gavaldà 2007, doi:10.1137/1.9781611972771.42); Theil–Sen slope (Sen 1968, doi:10.1080/01621459.1968.10480934); Huber regression (Huber 1964, doi:10.1214/aoms/1177703732); LSTM (Hochreiter, Schmidhuber 1997, doi:10.1162/neco.1997.9.8.1735); GRU (Cho et al. 2014, doi:10.3115/v1/D14-1179); transformer (Vaswani et al. 2017, doi:10.48550/arXiv.1706.03762); Optuna (Akiba et al. 2019, doi:10.1145/3292500.3330701); HiGHS solver (Huangfu, Hall 2017, doi:10.1007/s12532-017-0130-5).
