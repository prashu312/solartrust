# Mathematics

Symbols: G irradiance (W/m²), θ angle, T temperature (°C), P power (kW), E energy (kWh). Worked numbers for noon on 15 June 2019 come from the program and can be seen on **Data and Integrations**.

## 1. Sun position

pvlib uses the NREL solar position algorithm. The angle of incidence on a panel with tilt β and azimuth γ_p is

`cos θ = cos θz cos β + sin θz sin β cos(γs − γp)`

Example, 12:00 to 13:00: elevation 72.7°, so θz = 17.3°; azimuth 152.7°; β = 25°, γp = 180°. `cos θ = 0.955 × 0.906 + 0.297 × 0.423 × cos(27.3°) = 0.865 + 0.112 = 0.977`.

Clock time is not solar time: this hour is before solar noon because of daylight saving and longitude.

## 2. GHI, DNI and DHI

`GHI = DNI × cos θz + DHI`

NASA gives only GHI. The Erbs model estimates the diffuse share from the clearness index `kt = GHI / (G0 cos θz)`:

- kt ≤ 0.22: `DHI/GHI = 1 − 0.09 kt`
- 0.22 < kt ≤ 0.8: `0.9511 − 0.1604 kt + 4.388 kt² − 16.638 kt³ + 12.336 kt⁴`
- kt > 0.8: `0.165`

Example: kt = 0.7 gives `0.9511 − 0.1123 + 2.1501 − 5.7068 + 2.9619 = 0.244`, so about 24% is diffuse.

## 3. Irradiance on the panels

`POA = beam + sky diffuse + ground reflected`

- Beam: `DNI × max(cos θ, 0)`
- Sky (Hay–Davies): `DHI × [Ai × Rb + (1 − Ai)(1 + cos β)/2]`, with `Ai = DNI / extraterrestrial normal irradiance` and `Rb = cos θ / cos θz`
- Ground: `GHI × ρ × (1 − cos β)/2`, with ρ = 0.2

Example, NSRDB: 883 + 140 + 9 = **1,032 W/m²**, from GHI 1,002. Ground part: `1002 × 0.2 × (1 − 0.906)/2 = 9.4`. Isotropic and Perez sky models are available for comparison.

The hour is split into six ten-minute steps. Inside it GHI follows the sun's height. This keeps sunrise and sunset hours correct. **Ground sensor values are already in the panel plane and are never tilted again.**

## 4. Cell temperature

Sandia model: `T_module = G × exp(a + b × wind) + T_air`, `T_cell = T_module + (G/1000) × ΔT`. For open-rack glass-polymer modules a = −3.56, b = −0.075, ΔT = 3 °C.

Example: air 27.2 °C, wind 2.5 m/s. `1032 × exp(−3.56 − 0.1875) = 24.3`; `24.3 + 27.2 + 3.1 = 54.6 °C` (the program gives 54.7 before rounding its inputs).

## 5. DC and AC power

`P_dc = P_kWp × G/1000 × [1 + γ (T_cell − 25)] × (1 − loss)`, γ = −0.0044 per °C

Losses multiply: `loss = 1 − Π(1 − loss_i) = 9.6%`.

Example: `892.8 × 1.032 × (1 − 0.0044 × 29.7) × 0.904 = 921.4 × 0.8693 × 0.904 = 724 kW`.

Inverter (PVWatts), with ζ = P_dc / P_dc0, P_dc0 = 706/0.96 = 735.4 kW and reference efficiency 0.9637:

`η = (0.96/0.9637) × (−0.0162 ζ − 0.0059/ζ + 0.9858)`, `P_ac = min(η P_dc, 706)`

Example: ζ = 0.985; η = 0.9962 × (−0.0160 − 0.0060 + 0.9858) = 0.960; `P_ac = 695 kW`. The meter read 612.8 kW.

## 6. Energy and performance

`E = Σ P × Δt`. Four quarter-hours at 624.00, 617.60, 593.28 and 616.32 kW average 612.80 kW, which is 612.80 kWh in that hour. The whole day sums to 4,794.24 kWh.

- Specific yield = E / kWp: `4794.24 / 892.8 = 5.37 kWh/kWp`
- Performance ratio = specific yield / (plane irradiation in kWh/m²)
- Capacity factor = E / (AC limit × hours)
- Signed gap = expected − measured; relative gap = gap / expected

Example, with the NSRDB physics estimate: `(5680 − 4794) / 5680 = 15.6%`. With the learned correction: `(4917 − 4794) / 4917 = 2.5%`.

## 7. Error measures

With e = prediction − measurement: `MAE = mean |e|`, `RMSE = √mean(e²)`, `bias = mean(e)`, `NRMSE = RMSE / 706`, `R² = 1 − Σe² / Σ(y − ȳ)²`.

Example: measured 0, 10, 20; predicted 1, 8, 23. Errors 1, −2, 3. MAE = 2, RMSE = √(14/3) = 2.16, bias = 0.67.

## 8. Regression and residual learning

Ridge regression minimizes `Σ(y − xᵀw)² + α‖w‖²`, with solution `w = (XᵀX + αI)⁻¹Xᵀy`.

A direct model learns `y ≈ f(x)`. A hybrid model learns what physics gets wrong:

`ŷ = clip(P_physics + f(x), 0, 706)`, where f is fitted to `y − P_physics`

Example: physics 695.5 kW, learned correction −80.8 kW, estimate 614.7 kW.

Gradient boosting adds small trees: `f_m = f_{m−1} + η h_m`. Each tree minimizes a second-order approximation of the loss plus a penalty on leaf values.

## 9. Physics-regularized network

With outputs as a share of the AC limit:

`L = mean(ŷ − y)² + 0.1 mean(ŷ − P_phys)² + 1.0 mean(max(0, −ŷ)²) + 1.0 mean(max(0, ŷ − 1)²) + 0.1 mean(ŷ_night²)`

The terms fit the data, stay near physics, forbid negative power, forbid power above the limit, and expect darkness at night. No differential equation is solved, so this is not a PINN in the usual sense.

Example: ŷ = 0.8, y = 0.7, P_phys = 0.9: `0.01 + 0.1 × 0.01 = 0.011`; the other terms are zero.

## 10. Prediction ranges

Split conformal prediction: on n calibration hours compute `r = |y − ŷ|`. The half-width q is the ⌈(n + 1)(1 − α)⌉-th smallest value. The range is `ŷ ± q`, clipped to 0…706. SolarTrust calculates q separately for six bands of predicted output.

Example: n = 99, 90% aim: use the 90th smallest error.

The guarantee assumes that calibration and later hours are exchangeable. Time series are not exactly so, which is why achieved coverage is measured (88 to 90% in 2023).

## 11. Losses, seeds and bootstrap intervals

For model m, seed s and hour t the loss is `|y_t − ŷ_{m,s,t}|`. Three different quantities follow:

- **one seed:** mean over hours of that seed's loss;
- **expected over seeds (used everywhere):** `L_t = (1/S) Σ_s |y_t − ŷ_{s,t}|`, then the mean over hours;
- **ensemble:** `|y_t − (1/S) Σ_s ŷ_{s,t}|`. It is never larger than the expected loss.

Example: y = 100, two seeds predict 90 and 114. One seed: 10. Expected: (10 + 14)/2 = 12. Ensemble: |100 − 102| = 2.

**Calendar block bootstrap.** Every date of the period gets a sum of loss differences `D_d` and a number of hours `n_d`; a date without data has 0 and 0 and stays in its place. Draw 7-day blocks of consecutive dates until the period is filled. The statistic is `Σ D_d / Σ n_d` over the drawn dates. Repeat 2,000 times; the 2.5% and 97.5% quantiles are the interval. Treating observed days as neighbours would shorten gaps and give intervals that are too narrow.

**Non-inferiority.** H0: extra error ≥ δ, with δ = 0.02 × 706 = 14.12 kW. The satellite is non-inferior if the upper limit of the two-sided 95% interval is below δ. This is stricter than a one-sided 5% test, whose limit is shown as well.

**Several comparisons.** Holm's method sorts m p-values and multiplies the smallest by m, the next by m − 1, and so on, never letting them decrease. Example: 0.01, 0.03, 0.04 become 0.03, 0.06, 0.06.

**Block-free check.** A Diebold–Mariano type test on daily mean differences uses the Newey–West variance `γ₀ + 2 Σ (1 − k/(h+1)) γ_k`.

## 12. Incidents and detection

An incident needs at least three daylight hours in a row, within a day, below the 90% range. Missing energy is `Σ(ŷ − y)`. All daily detectors in experiment 8 use thresholds that raise alarms on 5% of calibration days, so their detection rates can be compared.

## 13. Degradation

Daily index `I = Σ measured / Σ physics` over bright hours away from the AC limit.

- Year on year: median of `(I(t + 1 year) − I(t)) / I(t)` over all day pairs. Seasons cancel.
- Theil–Sen: median of all pairwise slopes. Huber: regression that limits the pull of outliers.
- Interval: bootstrap of 60-day blocks.

Example: 0.93 rising to 0.934 a year later is `+0.43%`. A crossing date is shown only if the whole interval is below zero.

## 14. Money

Only hours with both a meter reading and an estimate count. With V the set of those hours:

- net gap = `Σ_V expected − Σ_V measured`; good hours offset bad ones
- hourly shortfall = `Σ_V max(0, expected − measured)`; it is larger, because ordinary model error does not cancel

Example: expected 100 and 100, measured 80 and 120. Net gap 0, hourly shortfall 20 kWh.

- Projected year = average yearly satellite estimate × (measured ÷ expected in the chosen dates). June alone no longer counts as twelve Junes.

- Exposure = `max(0, net gap) × value per kWh`. Example: 80 kWh expected, 60 measured, ₹3: **₹60**.
- Value per kWh = `tariff × own use + export tariff × (1 − own use)`
- Net present value: `Σ C_t / (1 + r)^t`. Example: −1,000 now and 400 a year for 5 years at 10%: `−1000 + 400 × 3.7908 = 516.3`
- Internal rate of return: the r that makes it zero; 28.65% in the example.
- Payback: `1000 / 400 = 2.5 years`.
- Levelized cost: discounted costs ÷ discounted energy.
- Loan payment: `L i / (1 − (1 + i)^−k)`

## 15. Maintenance plan

Choose `x_ij ∈ {0, 1}` (task i on day j) to maximize

`Σ x_ij [R_i × tariff × (H − j) − cost_i − downtime energy_ij × tariff]`

subject to: each task at most once; hours per day ≤ technicians × shift; total cost ≤ budget; no work on unsuitable days. HiGHS solves this integer program exactly.

Example: budget 1,000; task A costs 900 and regains 1 kWh a day; task B costs 500 and regains 300. At 0.1 per kWh over 180 days, B is worth `300 × 0.1 × 179 − 500 = 4,870` on the second day and A is worth less than nothing, so only B is chosen.

## 16. Availability

`P_scenario(t) = P_physics(t; changed plant and weather) × A(t)`. A(t) is 0 on days offline, 1 otherwise, and a fraction on one day if the number of days is not whole. Days, months and the year are sums of the same hours, so the twelve months always equal the year.

## 17. Forecast windows

For start time o and lead h the target hour is `o + (h − 1)`. A start time is allowed only if `period start ≤ o` and `o + h − 1 < period end`. "Up to 24 hours" averages leads 1 to 24; "exactly 24 hours" uses lead 24 only.

## 18. Drift monitors

- CUSUM: `S⁺ = max(0, S⁺ + z − 0.5)` with z the standardized daily value; an alarm at 8, then reset.
- Population stability index: `Σ (q_i − p_i) ln(q_i / p_i)` over ten bins of the reference. Each quarter is compared with the same quarter of 2019 and 2020.
- Change points: the segmentation that minimizes squared error plus a penalty, which is raised by `(1 + ρ)/(1 − ρ)` because neighbouring days are alike.

## 19. Federated averaging

Each round, plant k trains the shared weights on its own hours. The new shared weights are `w = Σ (n_k / n) w_k`. Only weights and the sums needed for scaling leave a plant.

## 20. Lifetime

Kaplan–Meier: `S(t) = Π (1 − d_i / n_i)` over failure times. Weibull: `S(t) = exp(−(t/η)^β)`, fitted by maximum likelihood with units that still work counted as censored. β > 1 means wear-out.

## 21. Monte Carlo and Shapley values

Monte Carlo draws sunlight, temperature, ageing, downtime, tariff and cost from the ranges you set, computes the year for each draw, and reports quantiles. The same seed gives the same result.

A Shapley value is an input's average contribution over all orders of adding inputs. The contributions and the model's average correction add up exactly to the learned correction. They describe the model, not physical cause.
