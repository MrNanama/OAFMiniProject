# layer1-autoresearch branch

Orphan branch: it shares no history or files with `main` or any other branch.
It holds the Layer 1 autoresearch work for the month-end stock-bond rebalancing project
(run of 2026-11-22, `python overnight.py --hours 12`, after a 50-trial placebo calibration).

## Contents
- Code and locks: `backtest_engine.py`, `engine.lock`, `run_trial.py`, `harness.lock`, `overnight.py`, `setup_placebo.py`
- Agent instructions and state: `program.md`, `candidate.json`, `notes.md`, `critique.md`, `state/` (journal, best), `logs/`
- Pre-registration records: `decisions.md`, `human_strategies.md`
- QC and placebo results: `qc_results/`, `results_placebo/results.csv`
- Calibration run archive: `archive/calibration_20261122/`
- Agent permissions: `.claude/settings.json`

## Not included
- `data/` (price series for SPY, TLT, IEF, SHY, Vanguard funds, risk-free rate; placebo copies). The repository is public, so data is not committed. `data/research/manifest.json` on the original machine records the source and hashes.
- `results/` (about 1,600 per-trial output files, about 255 MB).
- Holdout data (2020+): never on the machine.

To run trials, recreate `data/research/` locally. `data/**` is read-denied for the agent in `.claude/settings.json`.
