# Demonstration guide

Everything here works without internet after installation. All dates and numbers come from the real record of PVDAQ system 2107. In commands, macOS and Linux use `.venv/bin/python` instead of `.venv\Scripts\python`.

**The quickest route:** double-click `start_demo.bat`, or run `.\start-demo.ps1`. The **Demonstration panel** (<http://127.0.0.1:8000/demo>) opens when the program is ready.

---

## Part 1 — Before the demonstration

### Install once

Windows PowerShell, one line at a time, in the project folder:

| What | Windows PowerShell | macOS and Linux (written, not run by us) |
|---|---|---|
| Everything below in one step | `.\start-demo.ps1` | `sh start-demo.sh` |
| Python environment | `py -3.12 -m venv .venv` | `python3.12 -m venv .venv` |
| Python packages | `.venv\Scripts\python -m pip install --require-hashes -r backend\requirements.txt` | `.venv/bin/python -m pip install --require-hashes -r backend/requirements.txt` |
| Interface packages | `npm ci --prefix frontend` | the same |
| Build the interface | `npm run build --prefix frontend` | the same |
| Check the data | `.venv\Scripts\python scripts\data_tools.py verify` | `.venv/bin/python scripts/data_tools.py verify` |
| Create or update the database, load the plant, train the models | `.venv\Scripts\python scripts\prepare_offline_demo.py` | `.venv/bin/python scripts/prepare_offline_demo.py` |

### Every time

| What | Windows PowerShell |
|---|---|
| **Start** (or double-click `start_demo.bat`) | `.\start-demo.ps1` |
| Start with all outside calls refused | `.\start-demo.ps1 -Offline` |
| Start on another port | `.\start-demo.ps1 -Port 8010` |
| Is it ready? (second window) | `.venv\Scripts\python scripts\verify_demo.py` must end with **READY** |
| Reset the demonstration, keeping your data | `.venv\Scripts\python scripts\reset_demo.py` |
| Stop | Ctrl+C in its window |

Address: <http://127.0.0.1:8000>. The same program serves the pages, so there is no separate frontend to start. Models are loaded by themselves and compared with their checksums.

**Optional online services:** Data and Integrations → **Providers** → **Test**. Only new weather forecasts need the internet.

### The day before

1. Start with `-Offline`, turn Wi-Fi off, and run the readiness check.
2. Go through the five minutes once, aloud.
3. Press **Reset demonstration** on the Demonstration panel.
4. Copy the folder to a USB drive and save one PDF report. Pictures of every page are in [docs/screenshots](docs/screenshots).
5. Chrome or Edge, 100% zoom, light theme for a projector.

---

## Part 2 — Five minutes

Open <http://127.0.0.1:8000/demo> before you begin.

### Minute 1 — The problem

**Page:** Dashboard, **Whole of 2022**. Point at the dark gap in **Every hour since 2019**.
**Say:** "A meter says what a plant produced, not what it should have. Here it stood still for 17 days in bright sun. Sensors at the site can show that, but they cost money and fail too: during suspected downtime this one reported in only 41% of daylight hours. I tested whether free satellite data can take over."

### Minute 2 — The data is real

**Do:** Demonstration panel → **Data authenticity** → **Open inspector**.
**Expect:** 15 June 2019, 12:00. Meter **612.80 kW**, ground **947.93 W/m²**, NASA **831.25 Wh/m²**, NSRDB **1,002.25 W/m²** with a note that one sample was filled by the provider.
**Say:** "Four real 15-minute readings average to 612.80 kilowatts. The files come from a US national laboratory, and each has a checksum. The ground sensor lies in the plane of the panels, the satellites describe flat ground, so I convert them before comparing."

### Minute 3 — Physics and AI

**Do:** Dashboard → **Open verified research case, PVDAQ 2107**. Then Research Laboratory.
**Expect:** **4,794.24 kWh** measured. Physics alone with NSRDB expects 5,680; with the learned correction 4,917. In the laboratory, the leaderboard for 2023: physics 49.1 kW error, best model 43.3 kW.
**Say:** "Physics alone expects too much here. The model learned this plant's habits from 2019 and 2020. MAE is the average size of the error. The brackets are 95% intervals; if they include zero, the difference is not certain."

![June 15, 2019](docs/screenshots/01-dashboard-june-15.png)

### Minute 4 — A simulated fault

**Do:** Fault Detection → **Controlled fault injection**. Leave 24 December 2022, Lower output, 30%, 10 to 16. Press **Inject fault**.
**Expect:** "**Detected 4 hours after the fault began**". 3,164 kWh becomes 2,353.
**Say:** "This changes a copy, never the record. To be honest: I chose a day on which it is found. Over 614 days, a 30% loss on one day is flagged 58% of the time with ground sensors and only 18% with NSRDB."

### Minute 5 — The answer

**Do:** Research Laboratory → **Blind test on 2024 and 2025**. Then Reports → **Generate report** → **PDF**.
**Expect:** NSRDB **+8.8 kW (5.8 to 11.6)**, within 14.12. NASA POWER **+20.2 (15.2 to 25.7)**, not within.
**Say:** "I wrote the rules down before I downloaded these two years. NSRDB stays inside the limit of 2% of plant size, NASA does not. So at this plant NSRDB can replace the light sensor for energy accounting and large losses, not for moderate ones. It is one plant, and I have no confirmed faults, so I claim no more."

![Research laboratory](docs/screenshots/13-research-lab.png)

---

## Part 3 — Fifteen minutes

Minutes are targets. Use the words of Part 2 where a page repeats.

| Time | Page | Do | Expect | Say |
|---|---|---|---|---|
| 0:00 | Dashboard | **Whole of 2022** | 1,377,667 kWh measured, 1,448,056 expected | The problem, as in Part 2 |
| 1:00 | Plant Management | Point at the equipment record | 2,880 modules, 24 inverters, 25° | "The inverters add up to 662 kW, but the meter reaches 706 again and again, so I use 706 and test the difference." |
| 2:00 | Geospatial Intelligence | Point at the cells | Two cell sizes | "NASA describes about one degree with one number, NSRDB about 4 km." |
| 3:00 | Data and Integrations | Inspector, then the seven steps for NSRDB | 1,032 W/m² → 54.7 °C → 724.3 kW → 695.5 kW → −80.8 → 614.7 kW | "Sun position, light on the panels, heat, DC, AC, then the learned correction." |
| 4:30 | Live Monitoring | **Play** | Hours of June 2019 run | "This is a replay of the record, and it says so." |
| 5:15 | Digital Twin | Temperature change 10, then Tilt 45, then Shaded share 20 | 695.5 → 660.6 → 605.0 → 497.1 kW | "Each move runs the equations again on the server." |
| 6:30 | Energy Forecasting | Show the historical test; with internet, issue a forecast | Error by method and horizon | "A day ahead, XGBoost on recent output was off by 76 kW and 'same as yesterday' by 85. Large networks did not help." |
| 7:30 | Fault Detection | Open the February 2022 incident, then inject the fault | 62,877 kWh missing; detected after 4 hours | "The ground sensor was silent, the satellite was not. The data does not say why the plant stopped." |
| 9:00 | Explainable AI | Hour 15 June 2019, 12:00 | Physics 695.5, final 614.7, bars that add up | "These explain the model, not nature." |
| 10:00 | Financial Intelligence | Point at the yellow note | $7,039 exposure for 2022, range $0 to $18,778 | "Prices are assumptions, so this is not a proven loss." |
| 11:00 | Predictive Maintenance | Add a task from an incident, **Calculate schedule** | A schedule inside budget and hours | "The benefit is the user's estimate." |
| 12:00 | Research Laboratory | Blind test, then **All experiments** | As in Part 2 | As in Part 2, then: "39 experiments, and those that failed are here too." |
| 13:30 | AI Copilot | *Which satellite data source performed better?* | NSRDB, 57.1 against 65.8 W/m² | "It calculates the answer and shows the evidence. No language model." |
| 14:15 | Reports | **Generate report** → **PDF** | A stored report | Conclusion as in Part 2 |

## Part 4 — Thirty minutes, technical

Do Part 3 and stop for these points.

| Topic | Show | Key points |
|---|---|---|
| Equations | Inspector; [MATHEMATICS](docs/MATHEMATICS.md) | Work through `892.8 × 1.032 × 0.869 × 0.904 = 724 kW` |
| API | <http://127.0.0.1:8000/api/v1/docs>; [API_DOCUMENTATION](docs/API_DOCUMENTATION.md) | Pages, reports and tests use the same addresses. The interactive page loads from the internet; offline, show the document |
| Database | [DATABASE_SCHEMA](docs/DATABASE_SCHEMA.md) | Versioned with migrations; raw readings are never changed |
| Origin of data | **Verify all checksums now** | 62 of 62. The hourly table was rebuilt from raw files and agreed in all 35,064 hours |
| Training | Research Laboratory → **New experiment** → **Start experiment** | Train 2019–2020, choose and calibrate 2021. Never shuffled. The recipe is frozen when you press the button |
| Inputs | Datasets; [AI_MODELS](docs/AI_MODELS.md) | Light, temperature, wind, sun position, season, hour. Nothing from the meter or another source |
| Search for settings | New experiment → tuning | Only training and validation data. Start it, continue talking, come back |
| Significance | **Every table of this test** | Whole calendar weeks are drawn again 2,000 times, because neighbouring days are alike |
| Non-inferiority | The margin table | "Not significantly different" would prove nothing. At 1% NSRDB fails; at 2%, fixed in advance, it passes |
| Weak point | Table by sensor sampling | After November 2024 the interval reaches 14.9 kW and crosses the margin. Say it before they find it |
| Ranges | **Do the ranges hold?** | 90% ranges from 2021 held 88.7, 89.2 and 91.4% of blind hours |
| Drift | All experiments → Retraining policies | Retraining every quarter helped by 1.9 kW; waiting for an alarm did not |
| Repeat a result | `.venv\Scripts\python scripts\run_research_experiments.py --reproduce e05_substitution` | Compares every number with the stored one. Needs the research profile |
| Register | Model registry | Activate version 1, then version 2: that is a rollback. A changed file is refused |
| Tests | [TESTING](docs/TESTING.md) | Backend, interface, browser on four screen sizes |
| The audit | [REMEDIATION_TRACKER](docs/REMEDIATION_TRACKER.md) | "An outside review found 12 errors. I corrected them and repeated everything. The main answer stayed, but NSRDB's fault detection fell from 33% to 18%." |
| Limits | [Paper, section 10](docs/RESEARCH_PAPER_DRAFT.md#10-threats-to-validity-and-limitations) | One plant, no real fault labels, sensor without calibration record |

## Part 5 — When the examiner asks

| Request | Do |
|---|---|
| **Another date** | Dashboard: set From and To, **Apply**. Any day from 1 January 2019 to 31 October 2023 |
| **Change the tariff** | Financial Intelligence: type a new **Electricity tariff**, **Save and recalculate**. Doubling 0.1 to 0.2 doubles the exposure of $7,039 for 2022 |
| **Turn the panels** | Digital Twin: **Azimuth** to 270, or What-If Simulator for a whole year |
| **Show the original measurement** | Data and Integrations: choose the hour in the inspector |
| **Simulate a failure** | Fault Detection: choose *Shutdown*, **Inject fault**. **Restore original** ends it |
| **Train a model** | Research Laboratory → New experiment. Keep the defaults, give a name, **Start experiment**. It takes seconds. Or Model registry → **Train** |
| **Compare two models** | Run two experiments, tick **Compare** for both under My experiments; or use the leaderboard |
| **Show satellite data** | Geospatial Intelligence, or Research Laboratory → Datasets → Raw records |
| **Disconnect the internet** | Turn Wi-Fi off and carry on. Only new forecasts and provider tests stop |
| **Make a report** | Reports: choose a type, **Generate report** |
| **Why was this flagged?** | Fault Detection: open the incident, read **Evidence** and **What to check** |
| **Ask your own question** | AI Copilot. If it does not know, it says so |

## Part 6 — When something fails

The whole main demonstration works without internet.

| Problem | Do |
|---|---|
| No internet | Continue. `.\start-demo.ps1 -Offline` proves it |
| NASA or NSRDB is down | Nothing changes: archived data is used. Only their **Test** button fails |
| Forecast service down | Open an earlier forecast from the list on Energy Forecasting |
| Wrong inverter credentials | The page shows a failed test. Show the replay |
| No local language model | None is needed. Leave the offline assistant on |
| No graphics card | None is used |
| No inverter, sensor or other equipment | None is needed. Everything uses the record |
| Program does not start | `.venv\Scripts\python scripts\solartrust.py preflight`, then fix the line that says FAIL |
| Database does not open | Stop the program, rename `var` to `var_old`, start again. It is rebuilt in about a minute. Your own additions stay in `var_old` |
| Port 8000 in use | `.\start-demo.ps1 -Port 8010`, then open port 8010 |
| Interface missing, or port of `npm run dev` in use | `npm run build --prefix frontend` and use port 8000; the development server is not needed |
| Model file missing or changed | Research Laboratory → Model registry → activate another version or **Train** |
| Experiment interrupted | It is marked failed at the next start. Press **Retry** |
| Training is slow | Show **Published results**; they are stored |
| Browser refreshed or closed | Open the address again. Plant, source and dates are in it; a running job continues |
| 3D view does not work | Tick **Simple 2D view** |
| Page looks odd | **Reset demonstration**, or `.venv\Scripts\python scripts\reset_demo.py`. Data, models, incidents and experiments stay |
| Nothing works | Open the saved PDF and [docs/screenshots](docs/screenshots), and tell the story of the dark gap |
