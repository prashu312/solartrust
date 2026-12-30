# How research results are checked

| Question | Check | Where |
|---|---|---|
| Is the data what it claims to be? | SHA-256 of every file; hourly table rebuilt from originals; NASA values fetched again | `scripts/data_tools.py`, [DATA_VALIDATION_REPORT.md](DATA_VALIDATION_REPORT.md) |
| Does the future leak into training? | Periods never overlap; targets, features and history are tested by changing later values and seeing no effect | `test_dataset.py`, `test_audit.py` |
| Does a source get help from another? | The program refuses such inputs; the cleaning rule gives the same answer when all weather is deleted | `test_dataset.py`, `test_methods.py` |
| Do the mean and its interval belong together? | The interval's centre equals the difference of the two reported means | `test_04_…` |
| Do shown, exported and spoken numbers agree? | The page, the CSV and the copilot are compared with the stored file | `test_methods.py` |
| Can a result be repeated? | `run_research_experiments.py --reproduce` compares every number within 0.01% | [REPRODUCIBILITY.md](REPRODUCIBILITY.md) |
| Were the rules fixed first? | Git commits before the blind data was downloaded (not part of this public copy) | [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md) |

Results are never tuned to match the audit's numbers. Where a corrected result differs from an earlier one, both are shown.
