# Can public satellite data replace on-site irradiance sensors in photovoltaic performance assessment? A blind two-year test at one utility-metered plant

*Draft for an academic report. It has not been peer reviewed, and no claim is made that it would be accepted for publication. All numbers are read from the stored experiments; the tables are in [RESULTS.md](RESULTS.md).*

## Abstract

On-site irradiance sensors are the usual basis for judging photovoltaic output, but they cost money and fail. We test whether two public satellite products, NSRDB and NASA POWER, can take their place at an 892.8 kWp plant with a revenue-grade meter. Each source feeds the same photovoltaic physics and the same families of learned corrections, trained on 2019 and 2020 and chosen on 2021. The question, models, margin and statistics were fixed and committed before measurements from 2024 and 2025 were downloaded. On 8,440 blind daylight hours, the NSRDB system's mean absolute error was 41.7 kW against 32.9 kW with ground sensors: 8.8 kW more (95% interval 5.8 to 11.6), inside the margin of 14.12 kW (2% of the AC limit). NASA POWER added 20.2 kW (15.2 to 25.7) and did not pass. Learning lowered the error of NSRDB physics by 13.1 kW on blind data. The accuracy lost with satellites matters most for moderate faults: with equal alarm budgets, artificial 30% losses were flagged on 58% of days with ground sensors and 18% with NSRDB. The result is for one plant and one climate, and no confirmed faults were available.

**Keywords:** photovoltaic monitoring, satellite irradiance, NSRDB, NASA POWER, non-inferiority, residual learning, physics-regularized learning, conformal prediction, reproducibility

## 1. Introduction and motivation

A meter reading says how much a plant produced, not how much it should have. The expectation is usually calculated from an irradiance sensor in the plane of the modules. Sensors add purchase, calibration and cleaning costs, and they fail: at the second plant in this study, one of two light sensors read zero from 2019 to 2022 and the other failed in 2022, while the meter worked normally. Satellite products are free, cover years of history and do not break at the site. They also average over kilometres and describe a horizontal surface.

## 2. Related work

Drews et al. [1] combined satellite irradiance and system simulation to detect failures remotely. Van Gompel et al. [2] trained recurrent networks on satellite weather for fault diagnosis. Taghezouit et al. [3] review model-based detection. The inputs used here are described for NSRDB in [4], for the CERES product behind NASA POWER irradiance in [5], and for MERRA-2, which supplies the weather of both, in [6]. Physics follows [7]–[11]. Random forests [12], XGBoost [13], Shapley explanations [14], [15] and conformal prediction [18] are standard tools. Physics-informed networks [16] build a differential equation into the loss; ours does not, so we call it physics-regularized. Forecasts are judged against simple references as in [19], [20], and trends follow [21], [22].

This is a targeted search, not a systematic review.

## 3. Gap and contributions

Satellite-based monitoring is not new, and neither are the single methods. We did not find a study that combines the following, but only a systematic review could establish priority:

1. a **margin fixed in advance** and a non-inferiority test [23], instead of "no significant difference";
2. a **blind test** on two years of data opened after the rules were committed;
3. ground sensors and two satellite products compared through identical physics, hours and models on a revenue meter;
4. the effect on fault detection, uncertainty, trends and cost, not only on error;
5. software in which each number can be traced and repeated.

## 4. Questions and hypotheses

| | Hypothesis | Outcome |
|---|---|---|
| H1 (confirmatory) | The NSRDB-only system is within 2% of the AC limit of the ground system | **Supported on blind data** |
| H2 (second in sequence) | The same for NASA POWER | **Not supported** |
| H3 | Adding physics improves learning | Supported for tree models and ridge regression; mixed for neural networks |
| H4 | Physics penalties improve a network | Only closeness to physics did (-1.5 kW in 2023, -2.0 to -0.9); the full set was not certain with NSRDB |
| H5 | Learning beats physics | Not certain with satellites in 2023; clear for all sources on blind data |
| H6 | 90% ranges hold years later | Mostly: 88.7% ground, 89.2% NASA, 91.4% NSRDB |
| H7 | Pretraining without labels helps when labels are few | **Not supported**; with 7 labelled days it added 12.2 kW |

## 5. Data and preparation

**Plant 2107**, Arbuckle, California: 2,880 modules of 310 W, fixed at 25° facing south, 24 inverters. Meter 15 minutes, plane irradiance 5 minutes (15 minutes from November 2024), temperature and wind 15 minutes. NASA POWER is hourly at about 1°, NSRDB v4 half-hourly at about 4 km. **Plant 9068**, Kersey, Colorado: 4.7 MWp CdTe on trackers, used for transfer experiments.

Everything is converted to UTC. An hour counts only if every reading exists; nothing is interpolated. The supplied hourly table was rebuilt from the original files and agreed in all 35,064 hours. In the new files the provider changed the format; an overlap of 15,206 identical meter readings fixed the time convention without any model. Details: [DATA_VALIDATION_REPORT.md](DATA_VALIDATION_REPORT.md), [DATA_SOURCES.md](DATA_SOURCES.md).

**Missing data is not random.** In 2022, 131 of 365 days lack at least one common daylight hour. Incomplete days are dimmer (standardized difference -0.36) and have lower output (-0.64).

## 6. Method

**Physics.** Ground irradiance is used as measured. NASA's horizontal value is split with the Erbs model; NSRDB supplies its components. Both are tilted with the Hay–Davies model in ten-minute steps. Cell temperature, 9.6% losses and an inverter curve capped at 706 kW follow. The cap is the highest plausible reading of 2017 and 2018.

**Learning.** 18 models per source: physics, linear models, support vectors, forests, four kinds of boosting, networks, and models of the physics residual. A model never receives another source or anything derived from the meter. Hours that look like an outage are removed from training by a rule that uses only the meter and the sun's height, so that no weather source is favoured. See [AI_MODELS.md](AI_MODELS.md) and [MATHEMATICS.md](MATHEMATICS.md).

**Periods.** Train 2019–2020; validate January–June 2021; calibrate July–December 2021; test 2022; retrospective holdout January–October 2023, which had been examined several times; blind January 2024 to December 2025.

**Metrics.** Mean absolute error (primary), RMSE, bias, R². Percentage error is not used, because it explodes near zero. Daily energy is scored on complete days only.

**Statistics.** The estimand is the expected absolute error over five random seeds fixed in advance: for every hour the mean of five errors. The same per-hour losses give the means, the intervals and the rankings. Intervals use a paired moving-block bootstrap [24] over true calendar days (7-day blocks, 2,000 resamples); dates without data stay in their blocks. The satellite passes if the upper limit of the two-sided 95% interval is below 14.12 kW. Families of model comparisons use Holm's correction.

## 7. Results

### 7.1 Can a satellite replace the sensor?

![Extra error against the margin](figures/substitution.svg)

| Period | NSRDB extra error, kW | NASA POWER extra error, kW |
|---|---|---|
| 2022 | +9.3 kW (+6.1 to +12.4) | +17.4 kW (+12.8 to +21.9) |
| 2023, January to October | +8.3 kW (+5.4 to +11.1) | +20.9 kW (+16.6 to +25.5) |
| **2024 and 2025, blind** | **+8.8 kW (+5.8 to +11.6)** | **+20.2 kW (+15.2 to +25.7)** |

NSRDB is non-inferior at the preset margin; NASA POWER is not. Including variation between seeds the blind interval is 5.8 to 11.7 kW, and with 28-day blocks 3.9 to 12.6. The verdict holds on complete days and without provider-filled samples, and under all four cleaning rules in 2022 and 2023.

**It does not hold everywhere.** In the 4,719 blind hours after the site sensor changed to 15-minute sampling, the extra error was 10.6 kW (6.3 to 14.9), whose upper limit is above the margin. Before that it was 6.5 kW. At a margin of 1% (7.06 kW) NSRDB would fail in every period.

Daily energy on complete blind days was off by 384 kWh with ground sensors, 413 with NSRDB and 510 with NASA POWER, of 3,766 kWh on average.

### 7.2 Where does the error come from?

Changing only the weather source moved the physics error by 1 to 3 kW; changing only irradiance moved it by 11 to 18 kW. Under blind cloudy skies the ground system erred by 9.6 kW, NSRDB by 33.6 and NASA POWER by 82.2; under clear skies by 38.8, 40.6 and 44.8. Clear-sky errors of the ground system are not small, so part of the error belongs to the plant and the model, not to the sky.

### 7.3 Physics and learning

![Error of the models](figures/models.svg)

On blind data the best model improved on physics by 10.8 kW with ground sensors, 13.1 with NSRDB and 10.1 with NASA POWER; after Holm's correction 17, 14 and 14 of 17 models were better than physics. In 2023 alone no model was certain to beat physics with satellite inputs, which shows how much one year can mislead. Much of the gain is removal of bias: NSRDB physics was +43 kW too high.

Adding physics lowered the error of XGBoost in 2023 by 1.56, 1.25 and 1.47 kW (ground, NASA, NSRDB), each with an interval that excludes zero. Residual learning did not help the neural network with satellite inputs.

Averaging both satellite products was worse than NSRDB alone (+4.2 kW (+2.8 to +5.7) in 2023). Stacking helped with ground sensors (-3.4 kW (-5.3 to -1.5)) and not with NSRDB (+0.1 kW (-1.3 to +1.5)).

### 7.4 Faults and sensors

![Artificial 30% losses found](figures/faults.svg)

All daily detectors may alarm on 5% of calibration days. Losses of 50% were flagged on 100% of days with ground sensors, 73% with NSRDB and 18% with NASA POWER; losses of 10% were mostly missed by all. Autoencoders and other shape-based detectors were weakest, because a steady loss leaves the shape of a day almost unchanged. For lasting losses a CUSUM rule on the NSRDB shortfall found 30% after a median of 6 days and 20% after 10, with a false alarm in 11% of 30-day stretches. These rates are lower than in the first version of this project (33% for NSRDB at a 30% loss), because outages are no longer removed from calibration with NSRDB's own help.

A satellite can also check the sensor. With a rule set on calibration data, days with a sensor stuck at zero were recognized as a sensor problem on 97% of days, a sensor reading 20% low on 0%, and a plant losing 50% was called lost generation on 99%. With nothing wrong, 3% of days raised one of the two alarms.

When the sensor is lost for 30 days, switching to NSRDB gives 44.8 kW instead of 39.3; using past averages gives 87.8.

At plant 9068, eight inverter modules checked each other through a graph inferred from similarity. A 20% loss of one module, 2.5% of the plant, was found on 97% of days and the right module named on 93%, but 13% of normal module-days also raised an alarm, more than the 5% intended. A simple median of the other modules did almost as well.

### 7.5 Uncertainty, trend and drift

Ranges calibrated in 2021 held 88.7, 89.2 and 91.4% of blind hours at a 90% aim (ground, NASA, NSRDB). More elaborate methods, including a five-network ensemble and dropout, gave similar coverage at similar width; quantile boosting was wider. No decline of the plant can be shown: +0.32% a year with ground sensors (-0.97 to +2.01). Retraining every quarter lowered the error by 1.9 kW (-1.9 kW (-2.9 to -0.8)); waiting for an alarm did not help.

### 7.6 Forecasts

![Forecast error by horizon](figures/forecast.svg)

Without future weather, the best average error in January to October 2023 was 28.1 kW for the next hour (Persistence), 75.9 for 24 hours (XGBoost on recent output) and 85.3 for seven days (Temporal Fusion Transformer). "Same hour yesterday" gave 84.6 for 24 hours. The Temporal Fusion Transformer reached 85.2. These are averages over all hours up to the horizon. Every target lies inside its period, and all methods are scored on the same hours.

### 7.7 Another plant

At plant 9068, a model trained only at plant 2107 had an error of 16.3% of the AC limit in 2023, against 17.3% for physics and 15.9% for a model of its own. In the other direction transfer was worse than physics (+0.7 points). Federated averaging between the two plants reached 15.6% and 7.7%, against 15.8% and 7.9% for local training. Two plants show that transfer can work or fail, not how it does in general.

### 7.8 Maintenance and economics

No maintenance dates are published. A placebo test with 200 random dates found a "significant" change on 23% of them, where 5% is expected. A single before-and-after comparison must therefore not be trusted at this plant without a control.

We assume no sensor price. Counting only detection, a ground sensor is worth the energy that is saved by noticing a loss earlier; the break-even table is in [RESULTS.md](RESULTS.md). The largest value comes from moderate losses, where satellites are weakest.

## 8. Computing

Training one model takes from under 0.01 s (ridge) to about 6 s on a laptop processor without a graphics card.

## 9. Discussion

NSRDB is accurate enough here for energy accounting and for large or lasting losses. It is clearly weaker for moderate losses on single days and under broken cloud. An allowed increase in error is not equal accuracy, and the margin decides the verdict; it should come from the loss that has to be noticed. A practical design may keep one ground sensor and use the satellite as an independent witness for both the sensor and the plant.

## 10. Threats to validity and limitations

- **One plant and one climate** for the main question. Dry summers favour satellites.
- **The site sensor is a reference, not the truth.** It has no published calibration, and its sampling changed in the blind period.
- **The commit order is evidence, not proof.** The protocol was committed locally before the download; no third party stamped the time, and this public copy does not contain that history.
- **The margin** was chosen in the first version of this project after validation results were visible.
- **Gaps are not random.** Hours without a sensor cannot be scored.
- **Faults are artificial**, and no real fault labels exist, so real precision and recall are unknown.
- **Both satellite products share MERRA-2 weather.**
- **Exploratory results**, which is everything except H1 and H2, need confirmation elsewhere.
- **Forecast tests** assume that past satellite values are available at once, and issued weather forecasts were not archived.

## 11. Future work

The same frozen protocol on more plants and climates, India included; calibrated sensors; dated maintenance and fault records; archived weather forecasts; and designs with one sensor plus a satellite.

## 12. Conclusion

At this plant, a system that uses only NSRDB stayed within a preset 2% margin of a system with ground sensors on two years of blind data. NASA POWER did not. The price of dropping the sensor is slower detection of moderate losses.

## Reproducibility statement

Code, data checksums, the protocol and every stored result with its record of origin are in the repository. `scripts/run_research_experiments.py --reproduce` repeats any experiment and compares each number. See [REPRODUCIBILITY.md](REPRODUCIBILITY.md).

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
