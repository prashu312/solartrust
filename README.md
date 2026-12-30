# SolarTrust AI

**Understand. Predict. Optimize.**

![Executive dashboard](docs/screenshots/01-dashboard.png)

## 1. What is it?

A program that tells you how much electricity a solar plant *should* have produced, compares that with what the meter recorded, and shows how sure it is. It runs on one laptop, works offline after installation, and needs no paid service, key or extra hardware.

It also answers a research question with almost seven years of real data: **can free satellite data replace the light sensors at a solar plant?**

## 2. Which problem does it solve?

A meter says "300 kWh today". Is that bad? If it was cloudy, no. If the sun was shining, something is wrong. Without an independent expectation nobody can tell, and losses stay hidden. SolarTrust gives that expectation for each hour, with a range, and flags output that falls below it.

## 3. Why does monitoring matter?

Panels make no noise when they stop. In the record used here, the plant shows zero output in bright sun from 18 February to 7 March 2022, about 63,000 kWh below expectation. The earlier a loss is noticed, the less it costs.

## 4. Why check independently?

An inverter that reports its own output cannot prove that it is right. A sensor on the site can be dirty, stuck or dead together with the plant. A second estimate that shares nothing with them can check both.

## 5. Why satellite weather data?

It is free, covers most of the world, goes back years and does not break at your site. The price is accuracy: one value stands for kilometres of ground. This project measures that price.

## 6. Where do the generation values come from?

From the revenue meter of a real 893 kWp plant in Arbuckle, California, published by a US national laboratory as **PVDAQ system 2107**. It records mean AC power every 15 minutes. Four readings make one hourly value. An hour with a missing reading stays empty.

## 7. Where do the on-site weather values come from?

From the plant's own sensors, in the same public archive: light in the plane of the panels, air temperature and wind.

## 8. Where does the satellite data come from?

| Product | Light | Temperature and wind |
|---|---|---|
| **NSRDB** | Calculated from GOES weather satellite images, about 4 km cells | MERRA-2 weather reanalysis |
| **NASA POWER** | CERES SYN, about 1° cells | MERRA-2 |

SolarTrust does not talk to satellites. It uses the values these services publish. No satellite measures electricity.

## 9. How do we know that the times match?

Everything is converted to UTC. The archive does not say whether a time label marks the start or the end of an interval, so this was tested: with "start" the physics error is 39 kW, with "end" 60 kW. Clock changes are handled, the hourly table was rebuilt from the original files, and all 35,064 hours agreed. See [DATA_VALIDATION_REPORT](docs/DATA_VALIDATION_REPORT.md).

## 10. How does the physics work?

```mermaid
flowchart LR
  G[Ground sensors<br/>light on the panels] --> T
  N[NASA POWER<br/>horizontal light] --> D[Split into beam<br/>and sky light] --> P[Tilt to 25°]
  S[NSRDB<br/>beam and sky light] --> P
  P --> T[Cell temperature] --> DC[DC power<br/>hot cells give less] --> AC[Inverter<br/>at most 706 kW]
  AC --> ML[Learned correction] --> R[Expected output<br/>with a 90% range]
  M[Revenue meter] --> C{Below the range?}
  R --> C -->|3 daylight hours| I[Incident with evidence]
```

Example, 15 June 2019, 12:00, NSRDB: 1,032 W/m² on the panels → 54.7 °C cells → 724 kW DC → 696 kW AC. Equations: [MATHEMATICS](docs/MATHEMATICS.md).

## 11. How does the machine learning work?

Physics is general; a real plant has habits. A model learns the difference between physics and the meter from 2019 and 2020, and adds it: `expected = physics + correction`. Another period picks the model, a third sets the range, and later years test it.

```mermaid
flowchart LR
  A[2019–2020<br/>train] --> B[Jan–Jun 2021<br/>choose] --> C[Jul–Dec 2021<br/>set ranges] --> D[2022 and 2023<br/>look back] --> E[2024–2025<br/>blind test]
```

18 models are compared for each source, from straight lines to neural networks. See [AI_MODELS](docs/AI_MODELS.md).

## 12. Which research was done?

39 experiments: the main question, all models, learning with fewer inputs, wrong or missing sensors, artificial faults, ranges, forecasts up to seven days, ageing, retraining, a second plant in Colorado, learning without sharing data, and the value of a sensor. The rules were [written down](docs/RESEARCH_PROTOCOL.md) before the 2024 and 2025 data was downloaded, and that data was scored once. This copy does not contain the older history that shows the order.

## 13. What do the results show?

Mean absolute error in the blind years 2024 and 2025, 8,440 daylight hours:

| Weather from | Error | Extra error | Within the 14.12 kW margin set in advance? |
|---|---|---|---|
| Ground sensors | 32.9 kW | reference | |
| **NSRDB** | 41.7 kW | **+8.8 kW** (5.8 to 11.6) | **Yes** |
| NASA POWER | 53.2 kW | +20.2 kW (15.2 to 25.7) | **No** |

At this plant, NSRDB is good enough for energy accounting and for large or lasting losses. Learning improved on physics for all three sources in these years.

**Results against the idea** are reported too:

- A 30% loss on one day is found on 58% of days with ground sensors but only 18% with NSRDB.
- After November 2024, when the site sensor began to sample less often, NSRDB alone no longer met the margin (6.3 to 14.9 kW).
- With a 1% margin, NSRDB would fail.
- Mixing both satellites, pretraining, deep forecasting networks and autoencoders did not help.

Tables: [RESULTS](docs/RESULTS.md). Full text: [RESEARCH_PAPER_DRAFT](docs/RESEARCH_PAPER_DRAFT.md).

## 14. What can it not show?

- **Other places.** The main result is for one plant with dry summers.
- **Real fault rates.** There are no confirmed faults in the data. Test faults are artificial. An incident is a reason to look, not proof.
- **The present.** The California data is archived. The app replays it and says so.
- **True light.** The ground sensor has no published calibration record.
- **Money.** Prices are assumptions until you enter yours.
- **Lifetime, or the effect of cleaning.** The methods are ready, but the records are not published.

## 15. How do I install it?

You need Python 3.12 and, once, Node.js. Windows PowerShell, in the project folder:

```powershell
.\start-demo.ps1
```

This creates the Python environment, installs packages, builds the interface, checks the data, prepares the database and opens the browser. If PowerShell blocks scripts, see [TROUBLESHOOTING](TROUBLESHOOTING.md). Step by step, and for macOS and Linux: [SETUP_GUIDE](SETUP_GUIDE.md).

## 16. How do I run it?

Use the same command, or double-click `start_demo.bat`. Open <http://127.0.0.1:8000>. Stop with Ctrl+C. To refuse all internet access:

```powershell
.\start-demo.ps1 -Offline
```

| Group | Pages |
|---|---|
| Overview | Executive Dashboard, Plant Management, Geospatial Intelligence, Live Monitoring (replay) |
| AI intelligence | Digital Twin, Energy Forecasting, Fault Detection, Explainable AI |
| Optimization | Financial Intelligence, Degradation Analysis, Predictive Maintenance, What-If Simulator |
| Research | Research Laboratory, AI Copilot, Reports and Auditing, Data and Integrations |

## 17. How do I run the tests?

```powershell
.venv\Scripts\python -m pip install --require-hashes -r backend\requirements-dev.txt
```
```powershell
.venv\Scripts\python -m pytest -c backend\pyproject.toml --rootdir=. tests\backend -n 2
```
```powershell
npm test --prefix frontend
```
```powershell
npm run e2e --prefix frontend
```

Latest results: [TESTING](docs/TESTING.md).

## 18. How do I repeat the experiments?

```powershell
.venv\Scripts\python -m pip install -r backend\requirements-research.txt
```
```powershell
.venv\Scripts\python scripts\run_research_experiments.py --reproduce e05_substitution
```

This repeats one experiment and compares each number with the stored one. Leave out the name to repeat all. `--list` shows what is current. See [REPRODUCIBILITY](docs/REPRODUCIBILITY.md).

## 19. How do I present it?

[DEMO_GUIDE](DEMO_GUIDE.md) has scripts for 5, 15 and 30 minutes and a plan for when something fails. [VIVA_QUESTIONS](docs/VIVA_QUESTIONS.md) has answers to likely questions.

## 20. How do I extend it?

```mermaid
flowchart TB
  UI[React interface] -->|/api/v1| API[FastAPI]
  API --> PIPE[pipelines: pvlib physics]
  API --> ZOO[zoo and nets: 18 models<br/>behind one adapter]
  API --> OPT[engineering: finance, twin, planning]
  API --> JOBS[Background jobs]
  JOBS --> LAB[Frozen experiments]
  API <--> DB[(SQLite)]
  LAB --> REG[Model register<br/>SHA-256 checked] <--> DB
  PKG[Verified data package<br/>62 checksums] --> DB
  API -.optional.-> EXT[Open-Meteo, NASA POWER,<br/>inverter, local language model]
```

| Part | Technology |
|---|---|
| Interface | React 19, TypeScript, Vite, TanStack Query, ECharts, Three.js, MapLibre |
| Server | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic, SQLite |
| Physics | pvlib |
| Learning | scikit-learn, XGBoost; for research also LightGBM, CatBoost, PyTorch, Optuna and River |
| Optimization, statistics | SciPy (HiGHS), statsmodels |
| Reports | ReportLab, openpyxl |

| To add | Change |
|---|---|
| A plant | **Plant Management** → **Add a plant**, then import a CSV file ([format](SETUP_GUIDE.md#8-your-own-plant)) |
| A model | `backend/app/zoo.py`: a name, its settings and a branch in `fit`. The adapter, laboratory and register pick it up |
| An experiment | A function in `studies_ext.py` and a table in `tables.py`. Page, CSV and documents follow |
| A page | A file in `frontend/src/pages/` and a line in `App.tsx` |
| A database column | `db.py` and a new file in `backend/migrations/` |

```text
backend/app/      server, physics, models, experiments      backend/migrations/  database versions
frontend/src/     pages                                     frontend/e2e/        browser tests
data/verified/    original data with checksums              data/research/       stored results
scripts/          start, check, train, experiments          tests/backend/       tests
docs/             documents                                 var/                 your database and models
```

## More

All documents: [docs/README.md](docs/README.md). What works and what does not: [IMPLEMENTATION_STATUS](docs/IMPLEMENTATION_STATUS.md). What an outside audit found and how it was corrected: [REMEDIATION_TRACKER](docs/REMEDIATION_TRACKER.md).

Data: PVDAQ (CC BY 4.0), NSRDB (CC BY 3.0 US), NASA POWER, Natural Earth outlines, Open-Meteo forecasts (CC BY 4.0). Details in [DATA_SOURCES](docs/DATA_SOURCES.md).
