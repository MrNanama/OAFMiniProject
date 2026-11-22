\# decisions.md



\## 2026-11-22 Rules frozen



\### Scoring constants

FOLDS = 1997-2002, 2003-2008, 2009-2014; PLACEBO\_DIRS = +/-10; COMPLEXITY\_PENALTY = 0.1; MAX\_P = 6; MIN\_FOLD\_EVENTS = 20; MIN\_DEV\_EVENTS = 40; KEEP\_MARGIN = 0.2; TRIAL\_BUDGET = real 300 / calibrate 50.

Reason: all defaults kept. The three folds have equal length (6 years each), cover the whole development period and fall in different market regimes; taking the minimum fold t requires the effect to hold in every fold rather than being carried by one. The placebo shifts events by +/-10 trading days to mid-month, removing return patterns unrelated to month-end. The complexity penalty and MAX\_P limit fitting by adding parameters. At least 20 events per fold and 40 in total give each t a basic sample size. KEEP\_MARGIN = 0.2 stops noise-level improvements from being kept. The budgets of 300 real and 50 calibration trials let calibration finish overnight while still estimating S\_noise. No trial result had been seen, so there was no reason to depart from the defaults.

primary\_account = C (default); S is computed from Account C returns. bond is not counted in the complexity parameter count p.



\### Lock history

First lock run before the final pre-lock checks. After that: Chinese text removed from natural-language files (no Chinese text was found), setup\_placebo.py run. Rules re-locked with run\_trial.py --lock on 2026-11-22, before any trial was run. The scoring constants did not change between the two locks.



\### Source of the 1997-2002 fold

The harness reruns the same configuration on the matching Vanguard funds (TLT->VUSTX, IEF->VFITX, SHY->VFISX, SPY->VFINX). The funds cannot be shorted and do not trade at the close, so this fold shows that the return pattern exists, not that it was tradable.



\### Data QC (P2)

QC run: qc\_cfg.json, run\_id 20261121T232824-fb0c63; all events in 2014 or earlier.

An independent script, qc\_recalc.py (raw prices and dividends only, no engine code), recomputed three events (2008-10, 2009-03, 2010-12). Accounts A, B, C and both legs match the engine within 0.1 bp; directions match; MTD returns match.

Findings:

1\. When the engine resets share counts on a trade date, it uses NAV before that day's trading cost.

2\. The signal's MTD return uses adjusted prices: P\_t / (P\_{t-1} - D\_t). Account P\&L uses raw prices plus dividends. The README describes MTD the same way; no action needed.



\### Sources of the priors

The branch priors in program.md cite known results from the known-results section of program.md: Account C legs 37/24 bps; quarter-end 7 vs 88 bps; drift terciles -6/42/148 bps. These were computed on data through 2014-12 and exclude 2015 and later.

Literature: no additional literature read. The priors come from the development-period known results in program.md and a general understanding of fixed-weight pension rebalancing.



\### Harness change

Added item (5) to the critique checklist in program.md, directly after items (1)-(4): check notes.md conclusions against each branch's "Wrong if" condition, and list priors that no trial so far could have shown wrong. Reason: stop the agent from claiming a prior holds when the trial did not meet its stated condition.



\### setup\_placebo.py

Run on 2026-11-22, after the first lock and before the re-lock. It created: data\\placebo\_m10\\ and data\\placebo\_p10\\, one folder per placebo direction (-10 and +10 trading days), each with the same 10 price, rate and calendar files as data\\research..



\### Human strategies

HUMAN-1 (pre\_days = 3) and HUMAN-2 (signal = qtd\_drift, months = quarter\_end), written in human\_strategies.md before any agent results were seen.



\### Environment note (2026-11-22)

NumPy 2.5.5 in the Anaconda base environment; pyarrow, numexpr and bottleneck were compiled for NumPy 1.x and print import errors on every run. pandas falls back to its pure-NumPy code paths. Results unaffected: the QC recomputation matched the engine within 0.1 bp and the baseline gave S = -0.1847 as expected. The environment is kept unchanged until Layer 1 finishes so that all trials run on the same setup.

Trial 1 (baseline) already run: S = -0.1847, KEEP. A repeat run was rejected as DUPLICATE and not counted.



\### Human strategy runs (2026-11-22)

Trial 2 = HUMAN-1 (H2\_timing): config pre\_days = 3, signal\_offset = 6, as registered. S = nan; gate failed: beats\_bondonly. Fold t: 1997-2002 -0.11, 2003-2008 0.48, 2009-2014 2.92. Account C dev ETF mean 38.6 bps (stock leg 20.3, bond leg 18.3), permutation p = 0.005, quarter-end -17.9 bps vs other months 66.3 bps. DISCARD.

Trial 3 = HUMAN-2 (quarterly): signal = qtd\_drift, months = quarter\_end. S = nan; gates failed: beats\_bondonly, permutation (p = 0.176), concentrated (mean 37.4 bps, -10.3 bps excluding the top 5 events). n = 47. DISCARD.

Against the registered "Wrong if" conditions: both priors are judged wrong on the S criterion (S not above -0.18). Both strategies fail the beats\_bondonly gate, so part of the month-end return may be a fixed long-bond month-end effect; to be examined in the step 25 review.



\### Complexity count p

p counts config keys that differ from the engine defaults, not from the baseline (run\_trial.py line 18). Engine default pre\_days = 3 and signal\_offset = pre\_days + 1, so the baseline itself has p = 1 (pre\_days = 5). HUMAN-1: p = 1 (signal\_offset = 6 differs from the default 4; pre\_days = 3 equals the default). HUMAN-2: p = 3 (pre\_days, signal, months), not the registered 2. The difference does not change either result, because both S values are nan from failed gates.



\### Baseline signal

The baseline signal is mtd\_return\_diff, not mtd\_drift. HUMAN-2's qtd\_drift therefore changes two things at once: return difference -> drift from the 0.6 target weight, and month -> quarter.



\### Calibration attempt 1 (2026-11-22)

overnight.py --calibrate --hours 1 produced 0 trials. The agent's first Bash call (ls and cat) was denied under dontAsk, and it stopped instead of using the Read tool and the allowed python run\_trial.py command. A manual test confirmed that Bash(python run\_trial.py \*) matches on Windows. No trial was counted. Added tool rules to program.md (Read tool only, the single allowed command, keep going after a denial, ignore the known NumPy import errors) before any calibration trial existed, so calibration and the real run use the same instructions.



\### Calibration result (2026-11-22)

Second calibration run: 50/50 trials. S\_noise = -0.08 (trial 16: H1\_pressure, primary\_account A, pre\_days 5, signal\_offset 6; folds 0.12/0.57/1.32). Validation threshold: S > -0.08. The agent never read data/ and did not engage with the NumPy import errors.

On placebo data the agent's final report still judged H2\_timing as holding, one sizing clause (scale="signal") as holding, the TLT clause of leg\_balance as holding, and H1 as "leaning weak yes", with economic explanations attached. These are noise findings and show why the S\_noise gate is needed.

Engine request (1) in the calibration notes (baseline 11.5 bps instead of 61) is an artefact of the placebo data and is dropped. Requests (2), (3), (5), (6) go to the Layer 2 list. run\_trial.py is not changed in Layer 1.



\### Pre-run changes (2026-11-22)

Added Read(./decisions.md) to the deny list before the real run, so the real-run agent cannot read calibration conclusions. candidate.json restored to the baseline after calibration.

