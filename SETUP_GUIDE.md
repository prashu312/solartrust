# Setup guide

You need about 20 minutes, 3 GB of free disk space, and internet for the installation only.

## 1. Install the tools

| Tool | Version | Check |
|---|---|---|
| Python | 3.12 exactly | `py -3.12 --version` (macOS, Linux: `python3.12 --version`) |
| Node.js | 20.19 or newer (tested with 25.5) | `node --version` |
| Chrome or Edge | current | needed for viewing and browser tests |

Get Python from <https://www.python.org/downloads/> and Node.js from <https://nodejs.org/>. On Windows, put the project in a short path such as `C:\solartrust`; long paths stop some Python packages from loading.

## 2. Windows

**Short way.** Open PowerShell in the project folder. This does every step below, checks the data, waits until the server answers and opens the browser. It never deletes data:

```powershell
.\start-demo.ps1
```

If Windows blocks scripts, allow this one start only:

```powershell
powershell -ExecutionPolicy Bypass -File start-demo.ps1
```

**Step by step.** Run one line at a time:

```powershell
cd C:\solartrust
```
```powershell
py -3.12 -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install --require-hashes -r backend\requirements.txt
```
```powershell
npm ci --prefix frontend
```
```powershell
npm run build --prefix frontend
```
```powershell
.venv\Scripts\python scripts\start_demo.py
```

Open <http://127.0.0.1:8000>. Later, double-click `start_demo.bat`.

## 3. macOS and Linux

These commands were written for you but have not been run on these systems. Short way: `sh start-demo.sh`.

```bash
cd solartrust
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r backend/requirements.txt
npm ci --prefix frontend
npm run build --prefix frontend
.venv/bin/python scripts/start_demo.py
```

On macOS, XGBoost also needs `brew install libomp`.

## 4. Docker

Written but not run, because Docker is not available on the development laptop. Behind a company proxy, first read [docker/certs/README.md](docker/certs/README.md).

```powershell
docker compose up --build
```

## 5. What the first start does

It creates the database in `var/`, applies its versions, imports the verified package (62 checksums), trains three models, finds incidents and prepares three assessments. This took 51 seconds on the development laptop. Later starts skip it and take about 10 seconds. The steps can also be run alone:

| Step | Command |
|---|---|
| Check the laptop | `.venv\Scripts\python scripts\solartrust.py preflight` |
| Migrate, import and train | `.venv\Scripts\python scripts\prepare_offline_demo.py` |
| Start | `.venv\Scripts\python scripts\start_demo.py` |
| Start with every outside call refused | `.venv\Scripts\python scripts\start_demo.py --offline` |
| Start on another port | `.venv\Scripts\python scripts\start_demo.py --port 8010` |
| Check the running program | `.venv\Scripts\python scripts\verify_demo.py` |
| Remove temporary items | `.venv\Scripts\python scripts\reset_demo.py` |
| Stop | Ctrl+C in its window |

Checksums of every data file: `.venv\Scripts\python scripts\data_tools.py verify`.

One server serves both the interface and the API. There is no second service to start. Only to **change** the interface, run the server and, in a second window, the development page, which reloads on every edit:

```powershell
npm run dev --prefix frontend
```

**Updating from an earlier version.** Start as usual. Your data stays. The three prepared models get a new version made with the corrected cleaning rule; old versions stay in the model register, and a model that you chose yourself stays active. To be safe, copy the `var` folder first.

## 6. Optional: research profile

Adds PyTorch, LightGBM, CatBoost, Optuna and River (about 1 GB). It is needed only for neural networks, these two models, tuning and drift tests; their stored results are visible without it.

```powershell
.venv\Scripts\python -m pip install -r backend\requirements-research.txt
```

## 7. Optional settings

Set these as environment variables, or copy `.env.example` to `.env` for Docker.

| Name | Default | Meaning |
|---|---|---|
| `SOLARTRUST_PORT` | 8000 | Port on this computer |
| `SOLARTRUST_DATA_DIR` | `var/` | Database and models |
| `SOLARTRUST_OFFLINE` | 0 | 1 refuses every outside call |
| `SOLARTRUST_INVERTER_URL`, `SOLARTRUST_INVERTER_TOKEN` | empty | Your authorized read-only inverter feed (HTTPS) |
| `SOLARTRUST_ADMIN_TOKEN`, `SOLARTRUST_OPERATOR_TOKEN`, `SOLARTRUST_RESEARCHER_TOKEN` | empty | Turn on roles for a shared installation |
| `SOLARTRUST_OLLAMA_URL` | `http://127.0.0.1:11434` | Optional language model on this computer |

Never put a real token in a file that you commit.

## 8. Your own plant

**Plant Management** → **Add a plant**. Then **Data and Integrations** → **Import CSV readings**. Provide either mean power or energy per interval, with a UTC offset:

```csv
timestamp,interval_minutes,ac_power_kw
2024-01-15T10:00:00+05:30,15,55.47
2024-01-15T10:15:00+05:30,15,53.42
```

An imported plant can use the half-hour assessment, digital twin with manual weather, and plans. The hourly research pages need all four sources and work only with the verified plant.

An inverter feed must be an HTTPS address that returns a JSON list of `{"timestamp", "interval_minutes", "ac_power_kw"}` for the whole site. Get the owner's written permission and a read-only token first. Only GET requests are sent. No real inverter has been tested.

## 9. Start again from nothing

Stop the program and rename or delete the `var` folder. This removes plants, experiments, labels and reports that you added.
