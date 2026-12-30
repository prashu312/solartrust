# Testing

Recorded on Windows 11, Python 3.12.16, Node.js 25.5.0, Intel i5-1334U with 7.7 GB of memory, 30 December 2026.

| Suite | Command | Result |
|---|---|---|
| Backend, one process | `.venv\Scripts\python -m pytest -c backend\pyproject.toml --rootdir=. tests\backend` | **253 passed**, 8 min 17 s |
| Backend, two workers | the same with `-n 2` | **253 passed**, 4 min 51 s |
| Backend, all processors (12 workers) | the same with `-n auto` | **253 passed**, 7 min 9 s |
| Backend without the research packages, as on GitHub | the same with `-n 2` | **238 passed**, 15 skipped, 2 min 47 s |
| Interface components (Vitest) | `npm test --prefix frontend` | **10 passed**, 8 s |
| Browser (Playwright, Chrome) | `npm run e2e --prefix frontend` | **41 passed**, 2 min 43 s, at 1920×1080, 1366×768, 768×1024 and 390×844 |
| Python linter | `.venv\Scripts\python -m ruff check --config backend\pyproject.toml backend scripts tests` | Clean |
| TypeScript and ESLint | `npm run typecheck --prefix frontend`, `npm run lint --prefix frontend` | Clean |
| Production build | `npm run build --prefix frontend` | Built |
| Upgrade of the real database | copy first, then the original | All rows kept; three model versions added; second start changes nothing |
| Readiness | `.venv\Scripts\python scripts\verify_demo.py` | 13 of 13, READY |
| Repetition of experiments | `run_research_experiments.py --reproduce` | Experiments 5, 8 and 23 repeated: all 1,165 numbers agree |

With 12 workers this laptop runs out of memory, so two workers are faster. After these runs four sentences on the demonstration page and in reports were corrected; the 70 tests of `test_platform.py` and `test_methods.py` and all browser tests passed again.

**Keep the charger connected.** On a nearly empty battery Windows slows the processor, and 6 of 40 browser tests ran out of time. With the charger all 40 passed without any change.

First install the test tools: `.venv\Scripts\python -m pip install --require-hashes -r backend\requirements-dev.txt`. Some tests need the research profile; without it they are skipped with a reason.

## Strategy

- **Known numbers from outside.** Record counts, one reference day and checksums must match the supplied documentation.
- **Hand calculation.** Energy, exposure, NPV, IRR, payback, MAE and RMSE are compared with worked examples.
- **Physical sense.** No power above the limit, less power when hotter or shaded, no tilting of the ground sensor.
- **Honesty of research.** No target or cross-source inputs; periods never overlap; the same seed gives the same model; queued experiments ignore newer data.
- **Real use.** Each test has its own copy of a freshly prepared database. Browser tests run offline and fail if a page asks for any outside address.

| File | Covers |
|---|---|
| `test_dataset.py` | Package, tampering, counts, clock changes, rebuild, pipelines, leakage, splits, metrics, ranges |
| `test_audit.py` | The 12 audit findings, 75 checks |
| `test_methods.py` | Statistics, detectors, networks, second plant, lifetime methods, agreement of stored, shown and spoken numbers |
| `test_platform.py` | Pages' data, twin, scenarios, finance, incidents, injection, planning, experiments, jobs, registry, copilot, reports, roles, offline, reset |
| `test_physics.py`, `test_events_ml.py`, `test_ingest.py`, `test_api.py`, `test_research.py` | Half-hour assessment, imports, provider failure, exports, earlier research tools |
| `ui.test.tsx` | Missing values, plant time, loading, errors, retry, controls, jobs |
| `platform.spec.ts` | 16 pages with refresh, back button, replay, twin, fault, maintenance, simulator, experiment, copilot, PDF, readiness, phone menu |
| `app.spec.ts` | Earlier assessment and lab pages, old addresses, page width |

## Problems found by testing and fixed

- Refreshing a page opened from a dated link brought back the old dates.
- The offline map's background worker did not load in the production build.
- Report times were in UTC without saying so.
- A report chart compared partial months; it now shows daily averages.
- Short winter days were dropped from fault detection.
- Two assessment pages had two main headings.
- After upgrading a database from the earlier version, the story and history pages failed because old records had no validation period.
- **Found by the first run on GitHub:** pressing Back within a few milliseconds of a click could leave the reader on the wrong page (6 of 50 quick tries before the correction, 0 of 50 after). The check itself did not install the program's own packages.
- **In this round:** a stored experiment on wrong sensors was empty, because two tables were joined by different indexes; it was corrected and repeated. The demonstration page still said that a third of 30% losses are found; the sentence now reads the stored result.
- **Tests that were wrong, not the program:** one expected physics to match the meter during a shutdown at the second plant; one used day numbers where the corrected method needs dates; one looked for a word that appears twice on the page; one expected exactly zero spread from numbers that are not exact in binary.

## Remaining

- `effect_size` can return a huge number if every daily difference is identical apart from rounding. This does not occur in real data. It is left as it is, because changing shared code would mark the blind result as made with other code.
- A new installation in an empty folder was last tested on 26 December 2026, before this round. An empty database is created by every test run.
- Not tested: Docker, macOS, Linux, a live inverter, a real local language model, screen readers, and many users at once.
