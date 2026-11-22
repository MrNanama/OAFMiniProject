# Backtest engine: interface for the automated research system

This README is for everyone on the team, and in particular for the person building the automated research loop (Person 4) and any AI agent that person uses. It explains what each file is, how to set things up, what the research loop may change, what it must not change, and how to call the engine.

The engine answers one question per call: for a given strategy configuration, what were the net, excess-of-cash, event-level returns on a given data split, and do they pass the robustness checks? It does not search. Searching is the research loop's job.

## Start here

| You are | Read |
|---|---|
| The backtest owner (Person 3) | [Setup for the backtest owner](#setup-for-the-backtest-owner), then [Changing the engine](#changing-the-engine-person-3) |
| Building the automated research loop (Person 4), or the AI agent working for them | [Setup for the automated-research teammate](#setup-for-the-automated-research-teammate), then everything from [What the research loop must not do](#what-the-research-loop-must-not-do) onwards |
| Anyone else | [Files and what each one is for](#files-and-what-each-one-is-for) and [Accounts](#accounts) |

## Files and what each one is for

| File or folder | Created by | Given to | What it is for | May the research loop edit it? |
|---|---|---|---|---|
| `datadownload.ipynb` | Person 2 / 3 | Whoever downloads data | Colab notebook. Downloads SPY, SHY, IEF, TLT, long-history proxies (VFINX, VFISX, VFITX, VUSTX), the risk-free rate (FRED DTB3) and the NYSE calendar, checks them, and saves `month_end_data.zip`. | No |
| `month_end_data/` | the notebook | Backtest owner only | The raw download, all dates up to January 2026, **including the test period**. Input to `prepare`. | Must not read it |
| `backtest_engine.py` | Person 3 | Everyone who runs backtests | The whole engine: data checks, event schedule, daily accounting, statistics, experiment log, split isolation, selftests and the command-line tool. | No (locked) |
| `engine.lock` | `lock` command | Sent with the engine | Records the SHA-256 of the reviewed engine. Every run checks that `backtest_engine.py` still matches it. | No |
| `README.md` | Person 3 | Everyone | This document. | No |
| `data/research/` | `prepare` command | Person 4 | Data up to 2019-12-31 (development and validation periods). **The only data the research loop may read.** | No |
| `data/holdout/` | `prepare` command | Backtest owner only | Full data including the 2020+ test period. Read only by `final`. | Must not read it |
| `handoff_autoresearch.zip` | `package` command | Person 4 | One zip with `backtest_engine.py`, `engine.lock`, `README.md` and `data/research/`. Contains no test-period data. | — |
| `results/results.csv` | every run | Kept by whoever runs experiments; sent back to the owner before the final test | One row per experiment, including failed and refused runs. The trial count for multiple-testing corrections comes from here. | Append-only: never edit or delete rows |
| `results/runs/<run_id>/` | every successful run | — | `config.json`, `summary.json`, `events.csv`, the primary account's daily ledger and the orders for that run. | No |
| `results/selection_report_development.csv` | `report` command | — | Ranking of development configs with neighbourhood score, Deflated Sharpe and pass flags. | Regenerated each time |
| `results/final_test.csv` | `final` command | — | Test-period results and how many distinct configs have been tested. | No |
| `oaf_month_end_rebalancing_colab.py` | earlier work | — | The previous Colab backtest. Superseded by the engine (results verified identical, see [Known limitations](#known-limitations)); keep it only for reference or its charts. | — |

## Requirements

* Python 3.9 or newer with numpy and pandas. Tested here with Python 3.13, pandas 3.0.5 and numpy 2.5.3; other pandas 2.x versions have not been tested.
* No internet access is needed after the data has been downloaded.
* All commands below are typed in a **terminal**, from the folder that contains `backtest_engine.py`: PowerShell or Command Prompt on Windows, Terminal on macOS or Linux. On Windows, if `python` is not recognised, type `py` instead.
* To use Google Colab instead of a local terminal, upload the files to the Colab session and put `!` in front of each command, for example `!python backtest_engine.py selftest`.

## Setup for the backtest owner

1. **Download the data.** Run `datadownload.ipynb` in Colab. It downloads `month_end_data.zip`.

2. **Make a project folder** containing `backtest_engine.py`, `README.md` and the unzipped data:

   ```text
   rebalancing-project/
   ├── backtest_engine.py
   ├── README.md
   └── month_end_data/
       ├── SPY_daily.csv
       ├── IEF_daily.csv
       ├── ... (other *_daily.csv files)
       ├── rf_daily.csv
       ├── trading_calendar.csv
       ├── data_check.csv
       └── metadata.json
   ```

   The CSV files must sit directly inside `month_end_data/`, not in a second folder inside it. Windows "Extract All" may name the folder `month_end_data_1` or similar. Either rename it or use that name after `--raw` in step 5.

3. **Open a terminal in the project folder.** For example `cd C:\Users\<you>\Documents\rebalancing-project` on Windows or `cd ~/Documents/rebalancing-project` on macOS.

4. **Check and lock the engine.**

   ```bash
   python backtest_engine.py selftest      # expect 19 lines starting with [PASS]
   python backtest_engine.py lock          # runs the selftest again, then writes engine.lock
   ```

5. **Split the data** into research and holdout folders.

   ```bash
   python backtest_engine.py prepare --raw month_end_data
   ```

   This creates `data/research/` (dates up to 2019-12-31) and `data/holdout/` (all dates).

6. **Build the hand-off zip** for the automated-research teammate.

   ```bash
   python backtest_engine.py package
   ```

   This writes `handoff_autoresearch.zip`. It refuses to run if the engine is not locked, if the engine changed after locking, or if `data/research/` contains test-period dates.

7. **Send `handoff_autoresearch.zip` to Person 4.** Keep `month_end_data/` and `data/holdout/` to yourself. Do not upload them to a shared drive the research agent can read.

8. Optional: run the first experiments yourself with `python backtest_engine.py grid` and `python backtest_engine.py report`.

## Setup for the automated-research teammate

1. **Unzip `handoff_autoresearch.zip` into a new, empty folder.** You should see:

   ```text
   autoresearch/
   ├── backtest_engine.py
   ├── engine.lock
   ├── README.md
   └── data/
       └── research/
           ├── SPY_daily.csv, IEF_daily.csv, ... (8 price files)
           ├── rf_daily.csv
           ├── trading_calendar.csv
           └── manifest.json
   ```

2. **Open a terminal in that folder and check the engine.**

   ```bash
   python backtest_engine.py selftest      # expect 19 lines starting with [PASS]
   ```

   If any run reports `EngineIntegrityError`, `backtest_engine.py` no longer matches `engine.lock`. Ask the backtest owner for a fresh hand-off zip instead of editing either file.

3. **Run the baseline experiments.**

   ```bash
   python backtest_engine.py grid          # 18 baseline configs on the development split
   python backtest_engine.py report        # ranking with multiple-testing information
   ```

   Results appear in `results/`.

4. **Build the research loop** as a Python script in the same folder, calling `run_experiment` (see [Python interface](#python-interface) and [Recommended loop](#recommended-loop)). Write the loop's instructions in your own `program.md`, and copy the rules from [What the research loop must not do](#what-the-research-loop-must-not-do) into it.

5. **If the loop needs something the engine does not offer** (a new signal, a new event type, a new metric), write the request down and send it to the backtest owner. The owner implements it, runs the selftest, re-locks and sends a new hand-off zip. Results produced by different engine versions have different `engine_sha256` values and should not be ranked together.

6. **When candidates are ready:** run them on `validation` (10 runs in total for the whole project). Then send the whole `results/` folder and the chosen config as a JSON file to the backtest owner. The owner copies `results/` into the project folder and runs `python backtest_engine.py final --config cfg.json --hypothesis "..."`. The final test only accepts a config that has a successful validation run in `results/results.csv`.

## Command reference

| Command | Who runs it | What it does |
|---|---|---|
| `python backtest_engine.py selftest` | Anyone, after receiving or changing the engine | 19 checks of timing, dividends, flip costs, ledger reconciliation, look-ahead, split guards and config guards. |
| `python backtest_engine.py lock` | Backtest owner | Runs the selftest and writes `engine.lock`. |
| `python backtest_engine.py prepare --raw month_end_data` | Backtest owner | Creates `data/research/` and `data/holdout/`. |
| `python backtest_engine.py package` | Backtest owner | Writes `handoff_autoresearch.zip` (engine, lock, README, research data). |
| `python backtest_engine.py run --config '{"bond":"TLT"}' --split development --hypothesis "..."` | Research loop or a person | One experiment. `--config` takes a JSON string or a path to a JSON file. On Windows PowerShell, put the JSON in a file to avoid quoting problems. |
| `python backtest_engine.py grid` | Research loop or a person | The 18-config baseline grid on development. |
| `python backtest_engine.py report` | Research loop or a person | Prints and saves the selection report. Add `--split validation` for validation runs. |
| `python backtest_engine.py final --config cfg.json --hypothesis "..."` | Backtest owner only | Evaluates one validated config on the test period from `data/holdout/`. |
| `python backtest_engine.py synthetic --out synthetic_data` | Anyone | Writes random-walk data in the same format, with no real effect in it. Useful for testing the loop and for seeing how often a search "finds" something by chance. |

## Python interface

```python
from backtest_engine import run_experiment, selection_report, SEARCH_SPACE, DEFAULT_CONFIG

result = run_experiment(
    config={"bond": "TLT", "pre_days": 3, "post_days": 3, "leg_balance": "vol_parity"},
    split="development",                      # "development" or "validation"
    hypothesis="H1 with risk-balanced legs: is the pressure visible in both legs?",
    data_dir="data/research",
    log_dir="results",
)
result["status"]          # "ok" | "insufficient_events" | "failed" | "refused"
result["error"]           # message when failed or refused
result["summary"]         # flat dict of the metrics below (JSON-serialisable)
result["config"]          # normalised config actually run
result["config_hash"]     # identifies the config across runs
result["events"]          # DataFrame, one row per month-end (or threshold) event
result["accounts"]        # metrics for A, B, C, Fixed, BondOnly
result["diagnostics"]     # regressions and placebo tests
result["cost_curve"]      # primary account at 0, 1, 3, 5, 10 bps
result["warnings"]        # data and alignment warnings
```

`run_experiment` does not raise on bad configs or data errors by default. It returns `status="refused"` or `"failed"` and logs the row, so the loop can read the error and propose a different experiment. Pass `raise_errors=True` while debugging.

The CLI equivalent prints the same summary as JSON:

```bash
python backtest_engine.py run --config '{"bond":"TLT","pre_days":3}' --split development --hypothesis "..."
```

## What the research loop must not do

These are enforced by the engine where possible. Where enforcement is not possible (file access), the loop's own instructions (`program.md`) must state them.

1. **Do not edit `backtest_engine.py`.** After `lock`, every run checks the file hash against `engine.lock` and refuses to run if they differ. If the loop needs a new feature (a new signal, a new event type), it writes a request for Person 3. Person 3 implements it, runs `selftest`, and re-locks. Results with different `engine_sha256` are not comparable.
2. **Do not change frozen settings.** Costs, borrow fee, execution at the close, the one-day gap between signal and entry, cash interest, gross exposure, split dates, bootstrap settings and the validation budget live in `FROZEN` and `SPLITS`. Passing any of them in a config is refused (`ConfigError: ... are FROZEN engine settings`). Lowering costs to raise Sharpe is the most common way automated searches produce fake results.
3. **Do not read `data/holdout/` or any raw download folder.** `run_experiment` refuses any data folder containing dates after 2019-12-31, but an agent that can execute arbitrary code could still open the files directly. The holdout folder should not be on the machine, drive or path the agent can reach.
4. **Do not request `split="test"`.** It is refused. Only `run_final_test`, run by a person on one frozen candidate, reads the test period.
5. **Do not tune on validation.** Validation is limited to 10 logged runs in total (`FROZEN["validation_budget"]`). Use them only for candidates already chosen on the development split.
6. **Do not delete, edit or filter `results.csv`.** The number of rows is the number of trials. The Deflated Sharpe Ratio in `selection_report` uses it. Dropping failed or bad runs makes the best result look more significant than it is.
7. **Do not run without a hypothesis.** `hypothesis` is required. It should name which question the run tests (H1 pressure, H2 timing, H3 reversal, maturity, regime, sizing) so the final report can group results by hypothesis rather than by parameter.

## What the loop may change

Only the keys in `DEFAULT_CONFIG`, within `SEARCH_SPACE`. Configs are normalised before hashing: defaults are filled in, and keys that have no effect for the chosen options are set to `None`. Equivalent configs therefore get the same `config_hash` and are counted as one trial.

| Key | Allowed | Default | Meaning | Hypothesis it serves |
|---|---|---|---|---|
| `stock` | SPY, EFA, VFINX | SPY | Equity leg | Replication across equity markets |
| `bond` | SHY, IEF, TLT, VFISX, VFITX, VUSTX | IEF | Treasury leg | Is the effect stronger at some maturities? |
| `event_type` | month_end, threshold | month_end | Calendar month-end events, or a hypothetical threshold rebalancer | Calendar vs threshold rebalancing |
| `signal` | mtd_return_diff, mtd_drift, qtd_drift, threshold_drift | mtd_return_diff | What predicts the direction (see below) | H1, quarterly rebalancers |
| `months` | all, quarter_end, non_quarter_end | all | Month filter (month_end only) | Is the effect concentrated at quarter-ends? |
| `target_stock_weight` | 0.5, 0.6, 0.7 | 0.6 | Hypothetical fund target used in drift calculations | Sensitivity to the assumed policy |
| `pre_days` | 1–10 | 3 | Entry at the close of trading day −pre_days | H2 timing |
| `signal_offset` | 2–15, ≥ pre_days + 1 | pre_days + 1 | Signal computed at the close of day −signal_offset | Separates timing from information (see below) |
| `post_days` | 0–10 | 3 | Reversal leg exits at the close of day +post_days of the next month | H3 reversal |
| `min_abs_signal` | 0–0.2 | 0 | Trade only if \|signal\| ≥ this, in signal units | Magnitude matters? |
| `leg_balance` | dollar, vol_parity | dollar | 50/50 notional, or equal ex-ante leg volatility | Is the result just short equity beta? |
| `vol_lookback` | 20–250 | 60 | Trailing days for vol_parity, ending at the signal close | — |
| `scale` | fixed, signal | fixed | Constant gross, or gross proportional to \|signal\| | Magnitude matters? |
| `signal_scale` | 0.001–0.2 | 0.02 | gross = min(\|signal\| / signal_scale, 2) | — |
| `band` | 0.02–0.15 | 0.05 | Threshold events: hypothetical fund rebalances when \|drift\| ≥ band | Threshold rebalancing |
| `trigger_frac` | 0.5–1.0 | 0.8 | Threshold events: trade when \|drift\| ≥ trigger_frac × band | — |
| `hold_days` | 1–10 | 3 | Threshold events: length of the pressure leg | — |
| `primary_account` | A, B, C | C | Account whose results define `objective` | Choose the account that matches the hypothesis |

Cross-checks: stock and bond must be from the same family (ETF with ETF, proxy with proxy). `pre_days + post_days ≤ 15`. B and C need `post_days ≥ 1`. `threshold_drift` goes only with `event_type="threshold"`.

### Signals

All signals use adjusted closes up to and including the signal close and nothing later. The selftest checks this by changing every price after a signal date and confirming the signal, direction and leg weights do not change.

| Signal | Value | Trade direction |
|---|---|---|
| `mtd_return_diff` | stock MTD return − bond MTD return | > 0: short stock, long bond |
| `mtd_drift` | 60/40 stock weight after MTD returns − 0.6 (target set by `target_stock_weight`) | > 0: short stock, long bond |
| `qtd_drift` | the same weight drift since the last quarter-end | > 0: short stock, long bond |
| `threshold_drift` | drift of a hypothetical portfolio since its last threshold rebalance | > 0: short stock, long bond |

`mtd_return_diff` and `mtd_drift` always have the same sign, so with `scale="fixed"` and `min_abs_signal=0` they produce the same trades. They differ when the signal size is used (`scale="signal"` or `min_abs_signal > 0`).

### Timing conventions

Day 0 is the last trading day of the month. All trades are at the close.

| Default (`pre_days=3`, `post_days=3`) | Action |
|---|---|
| Close of day −4 (`signal_offset`) | Signal computed |
| Close of day −3 (`pre_days`) | Open pressure position (A, C, Fixed, BondOnly) |
| Close of day 0 | Close A, Fixed, BondOnly; open B; flip C |
| Close of day +3 of next month (`post_days`) | Close B and C |

A position opened at a close earns nothing from that day's price move.

**Timing and information are coupled by default.** With the default `signal_offset = pre_days + 1`, entering earlier also means using an older signal. To test only the trading window (H2), fix `signal_offset` across the configs being compared, for example `signal_offset=6` with `pre_days` in {1, 3, 5}.

### Threshold events

A hypothetical fund holds `target_stock_weight` in the stock and the rest in the bond, and drifts with adjusted prices. When |drift| reaches `band` at a close, the fund rebalances there and the portfolio is reset. The strategy trades the first time |drift| reaches `trigger_frac × band` after a reset: signal at that close, entry at the next close, pressure leg for `hold_days`, then the reversal leg for `post_days`. Events do not overlap. This is a simplified model of a threshold rebalancer, not a measurement of actual fund trades.

## Accounts

Every run computes five independent accounts on the same event schedule and the same ledger window, so their metrics are directly comparable.

| Account | Position | Question |
|---|---|---|
| A | Pressure window: short the relative winner, long the relative loser | H1: does the predicted rebalancing pressure show up? |
| B | Reversal window: opposite of A | H3: does the price pressure reverse? |
| C | A, then flip to B at day 0 | Is the combined trade worth its extra turnover? |
| Fixed | Pressure window, always short stock / long bond, all candidate events | Does the dynamic signal add anything over a fixed direction? |
| BondOnly | Pressure window, long bond only | Is the result just the known month-end Treasury return? |

B and C use the direction frozen at the signal date; the signal is not recomputed at month-end.

## Accounting rules (frozen)

* Share-based daily ledger. Shares are set from target weights × NAV at the trade close and then held constant until the next trade (no daily rebalancing back to target weights).
* Each day: price P&L on held shares; distributions on the ex-date (longs receive, shorts pay; dividends plus mutual-fund capital gains); borrow fee of 1% a year on short notional, calendar days / 365; interest on cash at the risk-free rate, calendar days / 360; then trades at the close with a one-way cost of 3 bps on traded notional for each leg, flips included.
* Signals use Adj Close; P&L uses Close + distributions, so dividends are not counted twice.
* Short sale proceeds sit in cash and earn the risk-free rate.
* **All reported returns are excess of the risk-free rate.** Daily excess P&L = NAV change − rf × previous NAV. This puts long-only (BondOnly) and long–short accounts on the same basis.
* Gross exposure is 1 (|stock weight| + |bond weight| = 100% of NAV) unless `scale="signal"`, capped at 2.
* Each event return is split into stock leg, bond leg and financing. They add up to the net event return.
* Idle days stay in the ledger, so annualised figures are not inflated by counting only days in the market.

## Data splits

| Split | Events with | Who may use it |
|---|---|---|
| development | final exit date ≤ 2014-12-31 | Research loop, unlimited runs |
| validation | signal date ≥ 2015-01-01 and final exit ≤ 2019-12-31 | Research loop, 10 runs in total, frozen candidates only |
| test | signal date ≥ 2020-01-01 | `run_final_test` only, by a person |

An event is counted in a split only if every date from signal to final exit is inside it. Look-back windows may use data from before the split start; that data was known at the time.

For ETFs the development split starts in January 2003. For the proxy pairs it starts when both funds have data (VUSTX in 1986, VFITX and VFISX around 1991; check `data_check.csv` for the actual first dates). Proxy results for 2003–2014 overlap with the ETF results and are not independent confirmation. What the proxies add is roughly 10–17 years of pre-2003 months.

## Metrics in `summary`

All event returns are net of costs and excess of the risk-free rate, in bps of NAV at the previous close (100 bps = 1%).

| Key | Meaning |
|---|---|
| `objective` | Newey-West t-statistic (2 lags) of the primary account's net event returns. Higher is better. Equal to the per-event Sharpe × √N up to the HAC adjustment. |
| `n_events` | Events traded by the primary account. Below 24 → `status="insufficient_events"`. |
| `mean_event_bps`, `median_event_bps` | Average and typical event return. |
| `t_nw` | Same as `objective`. |
| `sharpe_excess` | Annualised Sharpe of daily excess returns over the whole ledger window, idle days included. |
| `max_drawdown_pct`, `worst_event_bps` | Downside. The drawdown is measured on cumulative excess returns, so interest earned on idle cash does not hide losses. |
| `hit_rate` | Share of events with positive net return. |
| `years_positive_frac` | Share of calendar years with positive summed event return. |
| `mean_ex_top5_bps` | Mean after removing the five best events. Negative means the result depends on a few months. |
| `stock_leg_mean_bps`, `bond_leg_mean_bps` | Mean contribution of each leg. H1 predicts both legs contribute. |
| `mean_bps_cost5`, `mean_bps_cost10` | Mean event return if one-way costs were 5 or 10 bps. |
| `sharpe_fixed`, `sharpe_bondonly`, `mean_bps_fixed`, `mean_bps_bondonly` | Benchmarks on the same window. |
| `reg_slope_pressure`, `reg_t_pressure` | OLS of the risk-weighted long-stock/short-bond return over the pressure window on `drift_value`, HAC t-stat. H1 predicts a negative slope. Uses all candidate events, gross of costs. |
| `reg_slope_reversal`, `reg_t_reversal` | Same over the reversal window. H3 predicts a positive slope. |
| `gross_mean_bps` | Gross mean of the primary account's signed position, used by the placebos. |
| `perm_pvalue` | Share of 2,000 random permutations of the trade signs (across traded events) with a gross mean at least as high as observed. |
| `lag1_placebo_bps` | Gross mean when each event uses the previous event's signal. Should be near zero. |
| `sr_event`, `skew_event`, `kurt_event` | Inputs to the Deflated Sharpe Ratio. |

`result["accounts"][acct]` also contains a block-bootstrap 95% interval for the mean (`ci95_mean_bps_low/high`), subgroup means (quarter-end vs other months, stock-led vs bond-led months), annual figures and costs paid. `result["events"]` holds every event with its dates, signal, drift, direction, leg weights and each account's net and leg returns.

None of the intervals or p-values above correct for the number of configurations tried. `selection_report` does that.

## Choosing a candidate

```python
report = selection_report("results", split="development")
```

For each distinct development config it adds:

* `n_trials`: number of distinct configs run successfully on development. Every config the loop tries increases it.
* `dsr`: Deflated Sharpe Ratio of the per-event Sharpe, given `n_trials` and the spread of Sharpe ratios across trials. It estimates the probability that the true Sharpe is above what the best of `n_trials` unskilled strategies would show.
* `nbhd_objective`: mean `objective` over configs that differ only in timing keys (`pre_days`, `post_days`, `signal_offset`, `hold_days`), each by at most 2 days. A good timing window should have good neighbours. A single sharp peak is likely noise.
* Pass flags: `pass_cost5` (mean > 0 at 5 bps), `pass_beats_fixed`, `pass_beats_bondonly`, `pass_permutation` (p < 0.05), `pass_not_concentrated` (mean without the top 5 events > 0).

The report is sorted by `nbhd_objective` and saved to `results/selection_report_development.csv`.

Suggested rule for moving a config to validation: all five pass flags true, `nbhd_size ≥ 3`, and the leg decomposition consistent with the hypothesis. Report the DSR alongside, whatever its value. With roughly 140 ETF events in development, a single config needs a mean of roughly 20 bps per event for a t-stat near 2 (rough estimate assuming about 120 bps per-event volatility), so a high DSR after many trials is unlikely. A low DSR is a finding, not a bug.

## Recommended loop

Each stage tests one question. Keep the number of configs per stage small; every config is a trial.

| Stage | Configs | Question |
|---|---|---|
| 0 | `python backtest_engine.py grid` (IEF/TLT × pre 1, 3, 5 × post 1, 3, 5) | Baseline H1–H3 |
| 1 | Best baseline neighbourhood with `leg_balance="vol_parity"` | Does it survive when the equity leg no longer dominates? Do both legs contribute? |
| 2 | `signal_offset` fixed (e.g. 6), `pre_days` ∈ {1, 3, 5} | H2: is it the window or the information? |
| 3 | `signal="mtd_drift"` with `scale="signal"` or `min_abs_signal` ∈ {0.005, 0.01, 0.02} | Does the size of the drift matter? Check `reg_t_pressure`. |
| 4 | Same config with `bond` ∈ {SHY, IEF, TLT} | Maturity |
| 5 | `months="quarter_end"` with `qtd_drift`; `event_type="threshold"` | Quarterly and threshold rebalancers |
| 6 | Best config on VFINX/VFITX or VFINX/VUSTX | Does it hold in the pre-2003 months? |
| 7 | At most a few frozen candidates on `validation` | Out of sample |
| 8 | One candidate, by a person: `python backtest_engine.py final --config cfg.json --hypothesis "..."` | Test |

Minimal loop for an LLM agent:

```python
from backtest_engine import run_experiment, selection_report

history = []
while budget_left():
    proposal = agent.propose(history, search_space=SEARCH_SPACE)     # must return config + hypothesis
    res = run_experiment(proposal["config"], "development", proposal["hypothesis"])
    history.append({"config": res.get("config"), "hypothesis": proposal["hypothesis"],
                    "status": res["status"], "error": res["error"], "summary": res.get("summary")})
report = selection_report("results", "development")
```

Give the agent the `summary` dict and the `selection_report` table, not the raw ledgers. Tell it in `program.md` that its goal is to answer the hypotheses, including negative answers, not to maximise `objective`.

## `results.csv` columns

`run_id, timestamp_utc, status, error, split, hypothesis, config_hash, engine_version, engine_sha256, engine_locked, data_hash, data_dir, runtime_sec`, then `cfg_<key>` for every config key, then the summary metrics listed above and `n_warnings`. `data_hash` is computed from the SHA-256 of every data file used, so two results can be checked for using the same data.

`results/runs/<run_id>/` contains `config.json` (config, frozen settings, engine hash, file hashes), `summary.json` (all account metrics, diagnostics, cost curve, warnings), `events.csv`, `ledger_<primary>.csv` and `orders.csv`. Final tests go to `results/final_test.csv` and report how many distinct configs have been evaluated on the test split.

## Changing the engine (Person 3)

1. Edit `backtest_engine.py`.
2. Add a selftest for the new behaviour.
3. `python backtest_engine.py selftest`, then `python backtest_engine.py lock`.
4. Bump `ENGINE_VERSION` and note the change. Runs before and after the change have different `engine_sha256` and should not be ranked together.
5. Update this README if the interface changed, then run `python backtest_engine.py package` and send the new `handoff_autoresearch.zip`.

The selftest covers: no gain from a move at the entry close; a short loses on a move after entry; dividends not counted twice and paid by shorts; flip cost on traded notional; daily ledger reconciliation (leg P&L + financing = excess P&L) for all five accounts; no data after the signal close in signals or leg weights; signal strictly before entry; threshold events valid and non-overlapping; research loader rejects post-2019 data; config guards.

## Known limitations

* Verified against the earlier Colab notebook (`oaf_month_end_rebalancing_colab.py`) on the real 2003–2014 data for SPY/IEF 3/3, SPY/TLT 3/3 and SPY/TLT 1/5: with the risk-free rate switched off, A, B, C and Fixed give identical net returns on every common event (max difference 0.0000 bps). Remaining differences are by design: (1) the old notebook's development sample includes December 2014, whose reversal leg exits in January 2015; the engine excludes it so splits do not overlap; (2) BondOnly is sized at the bond-leg weight (50% with dollar legs) instead of 100%; (3) returns are excess of the risk-free rate, which changes long–short event returns by at most about 0.1 bps and lowers BondOnly by its financing cost.
* Costs and the borrow fee are assumptions, not historical spreads or borrow rates.
* Mutual-fund proxies cannot be shorted and are not traded at the close in practice. Their results measure whether the return pattern existed, not whether it was tradable.
* EFA's close includes stale prices from markets that closed earlier. Its signals and returns are misaligned by part of a day.
* DTB3 is quoted on a discount basis; the engine uses it as a simple annual rate.
* Test-set isolation depends on where the files are. The engine refuses research runs on folders with post-2019 data, but it cannot stop code that opens the holdout files directly.
* The validation budget counts runs in `results.csv`. Deleting the file resets it, which is one more reason the file must be append-only.
* Proxy start dates and whether every proxy still has data through 2019 depend on what Yahoo returns. Check `data_check.csv`.
