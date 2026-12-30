# Troubleshooting

Replace `.venv\Scripts\python` with `.venv/bin/python` on macOS and Linux.

| Problem | What to do |
|---|---|
| Anything unclear | `.venv\Scripts\python scripts\solartrust.py preflight` and read the line that says FAIL |
| "DLL load failed ... filename or extension is too long" | Move the folder to a short path such as `C:\solartrust` |
| PowerShell refuses `start-demo.ps1` | Double-click `start_demo.bat`, or run `powershell -ExecutionPolicy Bypass -File start-demo.ps1` for this one start |
| Port 8000 in use | `start-demo.ps1 -Port 8010` and open that port |
| The page is missing or old | `npm run build --prefix frontend`, then reload |
| No internet | Everything works except new forecasts and provider tests |
| NASA, NSRDB or the forecast service is down | Archived data is used. Earlier forecasts stay readable |
| A provider test fails | It is recorded for this plant only. Check the message; try again later |
| Wrong inverter credentials | Correct the environment variables and restart. The page shows a failed test, never the token |
| "Needs the research profile" | `.venv\Scripts\python -m pip install -r backend\requirements-research.txt` |
| No GPU | None is needed |
| No local language model | None is needed; answers are calculated |
| An experiment says "not enough data" | Follow the suggestion shown: longer dates or fewer filters |
| An experiment says the program changed | Duplicate it. Recipes run only on the version that froze them |
| A job was interrupted | It is marked failed at the next start. Press **Retry** |
| Training is slow | Close other programs. Use the published results in a presentation |
| A model file is refused | It was changed or lost. Activate another version or train again |
| The database will not open | Stop the program, rename `var` to `var_old`, start again. Your additions stay in `var_old` |
| Refresh shows another plant or date | The notice at the top says which part of the link was not valid |
| 3D view does not work | Tick **Simple 2D view** |
| Docker stops with a certificate error | See `docker/certs/README.md` |
| Tests stop while preparing the database | The message contains the real error. Slow computer: set `SOLARTRUST_TEST_SEED_TIMEOUT=1800` |
