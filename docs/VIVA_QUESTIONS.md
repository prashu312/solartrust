# Viva questions and answers

If time is short, prepare **Questions from a sceptical examiner** near the end first.

Answers use this project's own results. The numbers match [RESULTS.md](RESULTS.md).

## Dataset and authenticity

**1. How do you prove the dataset is genuine?**
The meter and sensor files come from a public US national laboratory archive with a DOI. All 62 files match their SHA-256 checksums, the hourly table was rebuilt from the raw files with identical results in all 35,064 hours, and NASA values downloaded again on 26 December 2026 matched exactly. A checksum shows a file is unchanged; the public source shows where it came from.

**2. Why was System 2107 selected?**
Its public record has everything needed together: a revenue-grade meter for the whole site, irradiance in the plane of the panels, weather, equipment data, location and an open licence, over several years.

**3. What does the reference day show?**
On 15 June 2019 the meter recorded 4,794.24 kWh in 24 hours. The program recalculates it from hourly values, and tests fail if it changes.

**4. Why are there 35,064 hours but only 21,934 matched?**
Four years contain 35,064 hours. A matched hour needs the meter, ground sensors, NASA and NSRDB. The ground irradiance file holds mostly daylight values from 2020, so most lost hours are nights.

**5. What are the 15,986 strict hours?**
Matched hours in which none of the NSRDB samples was filled in by the provider.

**6. Why are some ground sensor measurements missing?**
Loggers and sensors fail, lose power or are serviced, and the file mostly lacks nights from 2020. In daylight 4.3% is missing. The data does not give reasons, so the gaps are left empty.

**7. Why not interpolate missing values?**
An invented value would look like evidence. A gap during an outage is itself useful information.

**8. Is the missing data random?**
No. Hours left out were dimmer, 399 against 509 W/m², and held more suspected downtime, 15.4% against 0.4%. In 2022, incomplete days had clearly less output than complete ones. Results describe hours when every sensor worked, and experiment 16 shows how the answer changes with complete days only.

**9. What is a fill flag?**
A mark that the provider estimated a sample instead of retrieving it normally. In 2022, 36% of daylight hours had one. The app shows it and tests its effect.

## Solar radiation

**10. What is the difference between GHI, DNI, DHI and POA?**
GHI is all light on a horizontal surface. DNI is the direct beam measured facing the sun. DHI is light from the sky on a horizontal surface. POA is all light on the tilted plane of the panels. GHI = DNI × cos(zenith) + DHI.

**11. What is the difference between GHI and POA?**
GHI is irradiance on a horizontal surface; POA is irradiance on the plane of the panels. At noon on 15 June 2019, NSRDB GHI was 1,002 W/m² and the calculated POA was 1,032 W/m². Comparing them directly would be wrong.

**12. How do you compare horizontal and tilted radiation?**
Satellite values are converted to the 25° plane first: direct beam by the angle of incidence, sky light by the Hay-Davies model, and ground reflection. The ground sensor is already tilted and is not converted again.

**13. What is the clearness index?**
GHI divided by the irradiance above the atmosphere on a horizontal surface. Near 0.7 to 0.8 is clear; below 0.3 is heavy cloud.

**14. What is air mass?**
The length of the path of light through the atmosphere relative to the sun overhead. It is 1 at the zenith and about 2 at 60°.

**15. Why does the Erbs model matter?**
NASA hourly data gives GHI only. Erbs estimates how much is diffuse from the clearness index, so the beam can be tilted correctly.

**16. What is albedo?**
The share of light the ground reflects. We use 0.2, typical for grass and soil. At 25° tilt it adds only about 1%.

**17. Why split each hour into ten-minute steps?**
The sun moves within an hour. Near sunrise and sunset one position for the whole hour gives a wrong angle.

**18. Why is the sun not due south at noon by the clock?**
Daylight saving time and the position within the time zone shift clock time from solar time. On the reference day the 12:00 hour had azimuth 153°.

**19. What is a clear-sky model used for?**
It gives the light expected without clouds. Dividing by it shows how cloudy an hour was.

## Satellites

**20. Can a satellite directly measure generated electricity?**
No. It observes light reflected and emitted by the Earth and atmosphere. Surface irradiance is calculated from that, and we calculate power from irradiance. Only the meter measures electricity.

**21. Why are NASA and NSRDB measurements different?**
They use different satellites, methods and cell sizes: about 1° for NASA irradiance and about 4 km for NSRDB. A large cell averages clouds that a small cell separates.

**22. Which satellite source was better here?**
NSRDB: 57.1 W/m² average error against the ground sensor in the panel plane, against 65.8 for NASA. The difference is 8.7, with a 95% interval of 6.4 to 11.1.

**23. Is NASA POWER temperature measured by satellite?**
No. It comes from MERRA-2, a reanalysis that combines a weather model with many observations.

**24. Are the two satellite sources independent?**
Their irradiance is produced separately. Their temperature and wind both come from MERRA-2, so those are not independent.

**25. Why can satellites miss local shade or smoke?**
One value stands for kilometres of ground. A tree, a small cloud or dust on the glass is not visible in it.

**26. What is a geostationary satellite?**
One that turns with the Earth and always sees the same area. GOES watches the Americas and allows frequent images.

**27. Is the data live?**
No. The California record is archived. The app says historical replay. A live mode exists only for an authorized inverter feed, which was not available.

**28. What if satellite models perform worse?**
They do, on average. The question is whether the extra error is small enough for the decision. On blind data NSRDB passed the preset margin and NASA failed, and both results are reported.

## Semiconductors and photovoltaics

**29. How does a solar cell make current?**
Photons with more energy than the band gap create electron-hole pairs. The field of the p-n junction separates them, and current flows through an outside circuit.

**30. What is the band gap of silicon?**
About 1.12 eV at room temperature. Light with less energy passes through unused, and extra energy becomes heat.

**31. Why does output fall when panels are hot?**
Heat greatly increases the recombination current, which lowers voltage. Current rises only slightly. Power falls by about 0.44% per °C in our model.

**32. What are standard test conditions?**
1,000 W/m², 25 °C cell temperature and an AM1.5 spectrum. Real panels are usually hotter.

**33. What is the fill factor?**
Maximum power divided by open-circuit voltage times short-circuit current. It describes how square the I-V curve is.

**34. What does kWp mean?**
Peak DC power at standard test conditions. This plant has 2,880 × 310 W = 892.8 kWp.

**35. Why does shading one cell matter so much?**
Cells in series carry the same current, so a shaded cell limits its string. Bypass diodes reduce the loss. Our model treats shade as a uniform loss and states that it is simplified.

**36. What is a bypass diode?**
A diode across a group of cells that lets current go around a shaded or damaged group. It prevents hot spots.

**37. What is the performance ratio?**
Energy produced divided by energy expected from irradiance at the rated power. It was 75.5% for 2022 with the ground sensor.

**38. Why is cell temperature above air temperature?**
The panel absorbs light that it does not convert. At noon on the reference day the model gives 54.7 °C in 27.2 °C air.

**39. What is potential degradation of modules?**
Slow loss through effects such as light-induced change, corrosion and cracks. A published review reports rates near half a percent a year.

## Inverters and sensors

**40. What does an inverter do?**
It converts DC to AC, tracks the maximum power point, synchronizes with the grid and protects the system.

**41. What is maximum power point tracking?**
The inverter keeps changing the operating voltage to stay where voltage times current is highest.

**42. What is clipping?**
When DC power is above what the inverter can deliver, output stays flat at the limit. Lost energy cannot be seen in the meter, so clipped hours are left out of the ageing analysis.

**43. Why do you use 706 kW when the inverters total 662.4?**
The meter repeatedly levels off near 706 kW, and 671 hours exceed 662.4. We took the highest plausible reading of 2017-2018, before the study period.

**44. What is a pyranometer?**
A sensor that measures total irradiance over a hemisphere, often with a thermopile under a glass dome.

**45. Pyranometer or reference cell?**
A pyranometer responds evenly to a wide spectrum. A reference cell behaves more like a panel and responds faster. The dataset does not state enough detail to say which was used.

**46. Why must sensors be calibrated?**
Their sensitivity drifts and domes get dirty. A 2% sensor error becomes about a 2% error in expected energy.

**47. What is a revenue-grade meter?**
A meter accurate enough for billing. It is the best measured quantity in this project, but it can still fail.

**48. How do you check for a stuck sensor?**
We look for repeated identical values in daylight and for zero readings while satellites report strong sun.

## Physics model

**49. How is expected power calculated?**
Sun position, irradiance on the panels, cell temperature, DC power with losses, then an inverter curve capped at 706 kW.

**50. Which losses are included?**
The PVWatts defaults multiply to 9.6%. Availability loss is set to zero, because downtime is what we are looking for.

**51. Is the physics estimate independent of the meter?**
It uses weather and plant data only. The AC limit came from meter readings, but from years before the study.

**52. Why does NSRDB physics predict too much?**
Its irradiance is 38 W/m² above the ground sensor on average, and standard losses may be too small for this plant. The learned correction removes most of this bias.

**53. How do you know timestamps mark the start of an interval?**
It is not documented, so we tested it. On validation data the ground physics error is 39.1 kW with start labels and 59.5 kW with end labels.

**54. How do you handle clock changes?**
All calculation is in UTC. Spring days have 23 local hours and autumn days 25. The repeated local hour cannot be assigned and is left missing.

## Machine learning

**55. Why use AI when photovoltaic equations already exist?**
The equations use general assumptions about losses, soiling and the satellite. A model can learn this plant's regular deviations. On the blind years it lowered the error by 10 to 13 kW for every source. In 2023 alone the gain on satellite data was not certain, so one year can mislead.

**56. What is residual learning?**
The model predicts measurement minus physics. Physics carries the main behaviour and the model learns the smaller remainder.

**57. How do you prevent training data leakage?**
Periods follow each other in time and are never shuffled. The program refuses inputs derived from the meter or from another source. Tests change later values and check that nothing earlier moves. The rule that removes outages from training uses only the meter and the sun, so no weather source can help itself.

**58. How do you verify that the AI is not memorizing data?**
It is judged on later periods it never saw. The NSRDB system had an error of 37.9 kW on the validation half-year used to choose it, then 45.7 in 2022, 43.3 in 2023 and 41.7 in the blind years 2024 and 2025. New years are harder than validation, but the error does not grow with time.

**59. Why not a random train-test split?**
Neighbouring hours are alike. A random split puts near copies of test hours into training and makes results look too good.

**60. Why have validation and calibration sets as well?**
Validation chooses models. Calibration sets ranges. Using the same hours for both would make ranges too narrow.

**61. How does XGBoost work?**
It adds small decision trees one after another. Each new tree reduces the remaining error, with penalties that keep trees simple. The reason XGBoost is chosen for the pages is its exact explanations, not the best score.

**62. How does a random forest differ?**
Its trees are independent and averaged. That lowers variance. Boosting builds trees in sequence and lowers bias.

**63. Why did linear regression perform badly?**
Output bends at the inverter limit and depends on combinations of inputs, such as sun angle and cloud. A weighted sum cannot follow that.

**64. Which model is best?**
It depends on the source, and the leaders are close. On blind data: extra trees with ground sensors (32.4 kW), the physics-regularized network with NSRDB (41.7) and a neural network with NASA (52.7). The systems for the main question were chosen on 2021, before these numbers existed.

**65. Why does the app use physics plus XGBoost?**
It was chosen before testing because its contributions can be calculated exactly and it installs without PyTorch. It is slightly behind the best models.

**66. What do MAE and RMSE tell you?**
MAE is the average size of the error. RMSE punishes large errors more. RMSE is always at least as large.

**67. Why not use MAPE?**
It divides by the measured value, which is near zero in the morning and evening, so it explodes.

**68. What did the ablation show?**
Removing residual learning raised the NSRDB error by 1.5 kW in 2023 (0.7 to 2.4). Removing single inputs changed little because inputs overlap. Leaving temperature out even helped by 1.3 kW.

## Deep learning and forecasting

**69. Is your neural network a PINN?**
No. A PINN puts a differential equation into the loss. Ours adds soft penalties: stay near physics, no negative power, no power above the limit, none at night. We call it physics-regularized.

**70. Did the physics penalties help?**
As a set, not reliably: −0.4 kW in 2023 with an interval from −1.0 to +0.2. Tested one by one, only closeness to the physics estimate helped (−1.5 kW, −2.0 to −0.9). The limits on power changed nothing, because output is clipped anyway.

**71. What is an LSTM?**
A recurrent network with gates that decide what to keep and forget, so it can use longer histories.

**72. How does a transformer differ?**
It uses attention to weigh all past steps at once instead of reading them one after another.

**73. Why did deep models not win at forecasting?**
There are only two training years, and without future weather the main unknown is cloud. In 2023 XGBoost was best a day ahead with 75.9 kW; the Temporal Fusion Transformer reached 85.2, no better than "same hour yesterday" at 84.6. Only at seven days was it slightly ahead, 85.3 against 86.4.

**74. What is persistence?**
The guess that nothing changes. In 2023 nothing we tried beat it for the next hour, at 28.1 kW.

**75. What does observed future weather mean in the table?**
The model was given weather that nobody has in advance. It shows an upper limit and is not a usable forecast.

**76. How reliable is the live forecast?**
Its past accuracy could not be tested, because archived weather forecasts were unavailable. The page says the ranges are likely too narrow.

**77. What is early stopping?**
Training ends when validation error stops improving, and the best weights are kept. This limits overfitting.

## Explainable AI and uncertainty

**78. What is a SHAP value?**
An input's average contribution over all orders of adding inputs. The values plus the average add up to the prediction.

**79. Does SHAP show cause?**
No. It shows what the model used. Related inputs can share or exchange credit.

**80. Why is the shap package not used?**
XGBoost calculates exact tree contributions itself. That gives the same method with one package less.

**81. How do you calculate prediction uncertainty?**
With split conformal prediction. We measure errors on July to December 2021, take their 90% quantile in six output bands, and add it to both sides of the estimate.

**82. What does a 90% range mean?**
About 90 of 100 similar hours should fall inside. Three to four years after calibration, on blind data, it held 88.7% for ground, 89.2% for NASA and 91.4% for NSRDB.

**83. Why is coverage not exactly 90%?**
The method assumes later hours behave like calibration hours. Weather and plant change.

**84. What is a counterfactual here?**
The same hour with changed weather, for example 30% less sun. Physics and the model are both run again.

## Fault detection

**85. Does your application actually detect equipment failure?**
It detects output that is lower than weather explains. It lists possible causes and checks. It cannot confirm which part failed without inverter logs or an inspection.

**86. How do you validate fault detection without labelled faults?**
With controlled faults on copies of 614 held-out days, and the same alarm budget for every detector. That measures sensitivity to artificial faults, not real-world accuracy.

**87. How good is detection?**
On a single day with a 30% loss, 58% were flagged with the ground sensor, 18% with NSRDB and 5% with NASA. At 50% it is 100, 73 and 18%. Losses of 10% are mostly missed. If a loss lasts, a CUSUM rule on NSRDB finds 30% after a median of 6 days and 20% after 10.

**88. What is an equal alarm budget?**
Each detector's threshold is set so that it alarms on 5% of normal calibration days. Otherwise a detector could look good only by alarming often.

**89. What happened in February 2022?**
Output was zero from 18 February to 7 March, about 62,900 kWh below expectation. The cause is not in the data.

**90. Can you state a false-alarm rate?**
Not yet. That needs people to check real incidents. The app counts reviewed ones and shows a rate only from them.

**91. Why did autoencoders perform poorly?**
A steady loss keeps the shape of the day almost normal, and shape is what they learn. A direct comparison with expected energy is better.

**92. What is an isolation forest?**
It splits data at random. Unusual points are separated in fewer splits and receive a higher score.

## Digital twin and optimization

**93. What makes this a digital twin?**
It has the plant's real geometry and equipment and recalculates its physics for real or changed weather. It is not connected live, so a stricter definition would call it a digital model.

**94. Is the 3D view just an animation?**
No. The numbers come from the server's equations. The row positions are schematic because surveyed positions are not published.

**95. How is maintenance scheduled?**
An integer program chooses tasks and days that maximize recovered value minus cost, within budget, hours and weather limits. HiGHS solves it.

**96. Where do recovery values come from?**
The user enters them. They are estimates, so the plan is only as good as they are.

**97. Can you predict remaining useful life?**
No. That needs failure histories. We project when an index would cross a threshold, and only if a decline is proven. Here it is not.

**98. Is the plant degrading?**
No decline is shown. The year-on-year change is between +0.3 and +0.7% a year depending on the source, and all intervals include zero.

**99. What is Monte Carlo simulation?**
Running the calculation thousands of times with random inputs from chosen ranges to see the spread of results.

## Statistics and research method

**100. What is the main research contribution?**
A fair test of two satellite products against ground sensors with the same physics, hours and models, a margin fixed in advance, and a blind check on two later years, together with the effect on fault detection and uncertainty. The single methods are not new, and satellite monitoring was studied at least since 2006. Only a systematic review could show priority.

**101. What is a non-inferiority margin?**
The largest extra error accepted before looking at test results: 2% of the AC limit, or 14.12 kW. 'No significant difference' would not prove that a sensor can be replaced.

**102. Is the margin arbitrary?**
It is an engineering choice, and it was made after validation results were visible. With a 1% margin NSRDB would fail in every period. A user should choose it from the loss that must be noticed.

**103. What is a block bootstrap?**
Resampling whole weeks instead of single hours, because errors on neighbouring days are related. Our weeks are true calendar weeks: days without data keep their place with zero weight.

**104. Was the holdout dataset previously examined?**
2023 was. An earlier version called it unseen, but it had been looked at several times, so it is now called a retrospective holdout. That is why 2024 and 2025 were downloaded only after protocol 2 was committed, and scored once.

**105. Did you change anything after seeing results?**
Yes, and it is written down. In version 1 two experiments were rerun after design errors. After an outside audit, protocol 2 corrected the statistics and everything was repeated. In protocol 2, experiment 23 was repeated after a program error made its results empty. The blind test ran once; a program error had stopped it earlier, before any score was calculated.

**106. Could a result be due to chance?**
Any single result could be, especially near the edge. The main question was fixed in advance and tested on new data, its interval is 5.8 to 11.6 kW, and model comparisons use Holm's correction. Everything else is called exploratory.

**107. Do the results apply to India?**
That is not shown. Monsoon cloud, dust and other satellites could change them. The protocol can be repeated there.

**108. How can someone reproduce this?**
Install it and run `run_research_experiments.py --reproduce`. It repeats an experiment and compares every number with the stored one. Data checksums, code version, settings, seeds and package versions are stored with each result.

## Software

**109. Why FastAPI?**
It checks inputs against typed models and creates API documentation from the code.

**110. Why SQLite?**
It is one file, needs no server and is enough for one user. The access layer is SQLAlchemy, so PostgreSQL is possible for many writers, but that was not tested.

**111. What are database migrations?**
Numbered steps that change the structure safely. The current version is 0003.

**112. What happens if the server stops during training?**
The job is marked failed at the next start and can be retried. Its inputs are frozen, so the result is the same.

**113. How do you know a model file was not changed?**
Its SHA-256 is stored in the database and checked before the file is opened.

**114. Is the copilot a language model?**
No. Rules choose a calculation, and text search finds passages in the documents. An optional local model may only reword the answer.

**115. How does it work offline?**
Data, models, fonts and map outlines are on the laptop. Browser tests fail if a page asks for any outside address.

**116. How is the application protected?**
It listens only on this computer. Roles with tokens can be switched on. Uploads are limited and checked, and changes are recorded.

## Money and commercial use

**117. How is financial exposure calculated?**
The positive part of expected minus measured energy times the value per kWh. Example: 80 expected, 60 measured, ₹3 per kWh gives ₹60.

**118. Is exposure a proven loss?**
No. It has model error, and it uses an assumed price unless a contract value is entered.

**119. What are NPV and IRR?**
NPV is the value today of all cash flows. IRR is the discount rate at which NPV is zero.

**120. Why does the project work without additional hardware?**
The meter already exists and satellite data is public. Expected output is software. The cost is lower accuracy, which we measured.

**121. Can this system eliminate all physical sensors?**
No. The meter is always needed. At this plant NSRDB could replace the irradiance sensor for energy accounting and for large or lasting losses. For moderate losses on a single day the sensor is clearly better, 58% against 18%.

**122. What are the commercial limitations?**
One tested plant, no labelled faults, no live inverter tested, archive delays, provider terms, and no certification. It supports a decision to inspect; it does not replace an audit.

**123. Who would pay for this?**
Owners of plants without good sensors, maintenance companies that must decide where to go first, and auditors who need an independent estimate.

**124. Will dropping sensors save money?**
It depends on quotes and on the value of missed losses. The Financial page compares them, and leaves prices empty because we do not have verified ones.

## Questions from a sceptical examiner

**125. Are you directly communicating with satellites?**
No. Agencies receive the satellite images, turn them into irradiance and publish it. We download those published values.

**126. Is the data genuinely real?**
Yes, for the California plant: a US laboratory's public archive, with a checksum for every file. The Bengaluru plant in the app is generated for teaching and is labelled synthetic. All faults in the experiments are artificial and labelled.

**127. Why are historical observations used?**
Because the right answer is known. An estimate can only be scored when the meter value exists, and several years are needed to cover the seasons.

**128. How do you know the plant generation is accurate?**
It comes from a revenue-grade meter. In the overlap of the two provider formats 15,206 readings were identical, and the sum of the inverters was compared with the meter. A small meter error cannot be ruled out.

**129. Can satellites replace every ground sensor?**
No. That was shown for one use, energy accounting, at one plant, for one of two products and at a 2% margin. After the site's sampling changed in November 2024 the interval even crossed the margin (6.3 to 14.9 kW against 14.12).

**130. Why is NASA less accurate in this experiment?**
Its irradiance cell is about one degree wide, so it averages clouds over a region. Under blind cloudy skies its error was 82 kW, NSRDB 34 and ground sensors 10. It also gives only total horizontal light, so the direct part has to be estimated.

**131. Why did a simpler model outperform deep learning?**
A few thousand daylight hours a year and smooth physics suit trees and small networks. Deep forecasters need many examples of cloud patterns that recent output does not contain.

**132. Is the project operating in real time?**
No. It replays archived hours and says so. A live inverter connection is written but needs an owner's permission.

**133. Does an anomaly prove a fault?**
No. It means that output was lower than weather explains. Clouds missed by the satellite, soiling or a planned stop look the same. Someone has to inspect.

**134. Is the financial loss confirmed?**
No. It is an estimate of missing energy times a price. The price is an assumption until a contract value is entered, and the energy has a range.

**135. How do you know the results are statistically meaningful?**
The interval is made from whole calendar weeks, the same hours are compared, five random starts are averaged, and block lengths from 3 to 28 days give the same verdict. A second test method agrees.

**136. What did the audit find that you had missed?**
Twelve errors. The worst were totals that compared different hours, intervals from one seed beside averages of several, and forecast start times that reached past their period. Each now has a test. The main verdict stayed the same, but NSRDB's detection rate fell from 33% to 18%, because the old cleaning rule had used NSRDB to help itself.

**137. Which of your ideas did not work?**
Averaging both satellites, pretraining without labels, large forecasting networks, autoencoders for steady losses, and stacking with NSRDB. With 7 labelled days, pretraining even added 12.2 kW.

**138. Can this generalize to India or Japan?**
It is not shown. NSRDB's cells, monsoon cloud, dust and other mounting could change the answer. In a small check at a Colorado plant, a model from California was slightly better than physics, but in the other direction it was worse.

## Measurement and error

**139. What is the difference between power and energy?**
Power is the rate, in kW. Energy is power over time, in kWh. A mean of 400 kW during one hour is 400 kWh.

**140. How do errors propagate here?**
A 2% low irradiance sensor makes expected power about 2% low. In experiment 23, a sensor reading 10% low added 10 to 15 kW of error. Independent errors combine as the root of the sum of squares; shared errors add directly.

**141. What is electrical measurement uncertainty?**
The range in which the true value lies with a stated confidence. For this meter and sensor the provider publishes no calibration record, so we cannot state it, and call the sensor a reference, not the truth.

**142. Can a satellite check a ground sensor?**
Only for gross errors. Days with a stuck sensor were noticed 98% of the time, but a sensor reading 20% low on 2% at most, because satellite error hides it.

**143. What is a loss function?**
A number for how wrong a model is, which training makes smaller. We report absolute error; boosting and networks minimize squared error, plus penalties in the regularized network.

**144. Correlation or causation?**
Output after a cleaning may rise because weather changed. We tested this: 200 random dates gave a "significant" effect in 23% of cases, although nothing had happened. A comparison plant or a control is needed.

## More on learning methods

**145. What is a GRU?**
A recurrent network like the LSTM with two gates instead of three, so fewer parameters.

**146. What is a Temporal Fusion Transformer?**
A forecasting network that chooses its inputs at each step, reads history with an LSTM, looks back with attention, and gives several quantiles. Ours is small, and for one plant its static inputs are constants.

**147. What is an autoencoder?**
A network that compresses its input and rebuilds it. Unusual inputs are rebuilt badly, and that error is the alarm.

**148. What is self-supervised learning?**
Learning from data without labels, here by filling in hidden weather values. It did not help in this project.

**149. What is federated learning?**
Plants train together by exchanging model weights and not their hours. We simulated it with two real plants on one computer. The result was as good as local training, not clearly better. Weights can still leak information, and we did not test that.

**150. What is a graph neural network used for here?**
Inverter modules at the second plant are nodes, and similar ones are linked. Each is predicted from its neighbours. A 20% loss of one module was found on 97% of days, but 13% of normal module-days alarmed too, and a simple median did almost as well.

**151. What is drift detection?**
Watching whether errors or inputs change over time. Retraining every quarter lowered the error by 1.9 kW; waiting for an alarm did not help.

**152. Why five random seeds?**
A network's result depends on its random start. For each hour we average the error of five starts, and the same values give the mean and the interval. The average of five predictions is a different system and is shown separately.

## More on software

**153. What is REST?**
A way to build an interface in which every resource has an address and standard methods such as GET and POST. Pages, reports and tests all use the same addresses.

**154. Why React?**
The page is built from parts that redraw when data changes. Plant, source and dates are kept in the address, so a copied link opens the same view.

**155. How do background jobs work?**
A long task gets a row in the database and runs in a separate thread, so the page stays usable. Progress is saved, and a job can be cancelled or retried.

**156. How is concurrency handled?**
One heavy job at a time, database transactions, and a frozen recipe for each job. If the plant changes while a model trains, the model is kept but not activated by itself.

**157. How are models saved?**
As a file with a SHA-256 checksum and a database row holding its recipe. A changed file is refused before it is opened, because opening an unknown model file can run code.

**158. What is cached?**
Prepared tables and predictions in memory, under a key made of data, settings and version, so a change never shows an old answer.

**159. What does continuous integration do?**
On each push it installs the locked packages and runs linters, tests, the build and browser checks. The files are written; they run only after the project is pushed to GitHub.
