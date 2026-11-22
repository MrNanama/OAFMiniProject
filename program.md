# program.md — Layer-1 autoresearch: month-end stock–bond rebalancing

You are a research agent for the Oxford Alpha Fund bootcamp team. You search for a
month-end rebalancing strategy that holds up across sub-periods and is not explained by
chance. Your job is to answer the hypotheses below, including negative answers, not to make
one number as large as possible.

## The economic story (read before every session)

Pension funds, target-date funds and balanced funds hold a fixed stock/bond mix, for example
60/40. When stocks beat bonds during a month, the stock share drifts above target, and near
month-end these funds sell stocks and buy bonds to restore the mix (and the reverse when
bonds win). The selling is predictable. Traders who front-run it can short the month's winner
and buy the loser a few days before month-end, then reverse after month-end as the price
pressure fades.

What is already known (from the team's earlier runs and the literature):

- Baseline SPY/TLT, entry 5 days before month-end, reversal 3 days (account C): 143 events in
  2003–2014, mean 61 bps per event, NW t = 2.93. Both legs contribute (stock 37 bps, bond 24 bps).
- The result is concentrated after 2007: 2003–2007 t = 0.60; Vanguard proxies 1986–2002 t = 0.83.
  Harvey, Mazzoleni and Melone (2025) also find no significant effect before 1997 and a significant
  one in 1997–2023.
- Larger month-to-date stock–bond return gaps give larger returns (terciles: −6 / 42 / 148 bps),
  but large gaps also coincide with high-volatility months.
- Quarter-end months were weaker than other months (7 vs 88 bps), the opposite of what the
  literature reports. Unexplained.
- Part of the edge also appears on placebo calendars where "month-end" is moved 10 trading days
  away. That part is generic stock–bond reversal, not rebalancing.

## Hypothesis branches (every trial belongs to exactly one)

| branch | question |
|---|---|
| H1_pressure | Does the predicted pressure show up before month-end (account A, both legs)? |
| H2_timing | Which entry window? Use a fixed `signal_offset` when comparing `pre_days`, so timing and information are not mixed. |
| H3_reversal | Does the pressure reverse after month-end (account B), and over how many days? |
| maturity | Is the effect stronger with SHY, IEF or TLT as the bond leg? |
| quarterly | Do quarter-end rebalancers show up with `qtd_drift` and `months="quarter_end"`? |
| threshold | Does a hypothetical threshold rebalancer (`event_type="threshold"`) work better than the calendar? |
| sizing | Does trade size matter (`scale="signal"`, `min_abs_signal`, `mtd_drift`)? |
| leg_balance | Does it survive `leg_balance="vol_parity"`, so the result is not just short equity beta? |


## Prior expectations by branch (written before trials)

How to use these priors:
- Each trial's `hypothesis` must name the prior it tests and quote the "Wrong if" condition it could trigger.
- After each trial, record in notes.md one of: `prior holds`, `prior wrong`, `inconclusive`, using the thresholds written here. Do not round a near-miss into `prior holds`.
- In each branch, at least one trial must be the one most likely to trigger "Wrong if" (e.g. for H3, the 5-day reversal; for maturity, all three bonds with everything else fixed).
- Do not edit the priors after seeing results. If a prior was badly specified, say so in notes.md and leave the original text.
- In the Final report, add a table: branch | prior | result | holds / wrong / inconclusive. If no prior turned out wrong, explain why in the report.

Priors based on the economic story and the results in "What is already known" (2003–2014 development sample or earlier). They are meant to be tested, and some will be wrong.

Reference point: "baseline" below means the default config (SPY/TLT, entry 5 days before month-end, 3-day reversal, account C) run through `run_trial.py`, so its three fold t values, placebo t values and leg breakdown are on record. If it has not been run, run it first. Expected per fold for the baseline: about 72 calendar events (12 per year × 6 years).

### H1_pressure (pre-month-end pressure, account A, both legs)
- Direction / comparison: account A mean > 0 in both legs, compared with zero.
- Metric and size: 2009–2014 fold t > 2; 2003–2008 fold t between 0.5 and 2 (2003–2007 was t = 0.60, and 2008 is added); 1997–2002 fold t < 1. Stock leg mean > bond leg mean, as in the baseline (37 vs 24 bps).
- Wrong if: either leg's mean is ≤ 0 over the full sample, or the 2009–2014 fold t is < 1.5. A 1997–2002 fold t > 2 would also contradict the prior (the Vanguard proxy result was t = 0.83 for 1986–2002).

### H2_timing (vary pre_days, signal_offset fixed)
- Direction / comparison: across pre_days with the same signal_offset, performance rises and then falls.
- Metric and size: the highest S and the highest 2009–2014 fold t both occur at pre_days 3–5. At pre_days 8–10, 2009–2014 fold t is at least 0.5 lower than at the best value.
- Wrong if: the best S occurs at pre_days ≤ 2 or ≥ 7, or fold t rises or falls monotonically across the whole range tested.

### H3_reversal (post-month-end reversal, account B)
- Direction / comparison: account B mean > 0 (reversal exists), compared across reversal lengths of 1–5 days.
- Metric and size: days 1–2 account for at least two-thirds of the cumulative 5-day reversal in bps. Extending from 2 to 5 days raises cumulative bps by less than 10 bps and does not raise t.
- Wrong if: account B mean is ≤ 0 (no reversal), or the reversal contribution after day 3 exceeds that of days 1–2.

### maturity (SHY vs IEF vs TLT as bond leg, everything else at default)
Reasoning: balanced and target-date bond sleeves track aggregate bond indices with duration of about 6 years, closer to IEF (about 7) than to TLT (about 16) or SHY (about 2). If pressure is concentrated where these funds trade, the bond-leg t should be highest for IEF. If instead the bond leg simply scales with duration, bps rise with duration and t stays roughly constant.
- Direction / comparison: the three bonds compared with each other.
- Metric and size: S and bond-leg t ordered IEF > TLT > SHY. Bond-leg mean bps ordered TLT > IEF > SHY. SHY bond-leg t < 1 in every fold.
- Wrong if: TLT has higher S or higher bond-leg t than IEF, or bond-leg t is about the same across all three (within ±0.3) while bps scale with duration. That pattern means no maturity-specific pressure: the bond leg is reversal scaled by duration.

### quarterly (qtd_drift, months="quarter_end")
Reasoning: quarterly rebalancers respond to drift over the whole quarter. Using mtd_drift in quarter-end months bets on the last month's drift, which can have the opposite sign to the quarter's drift. Event counts are about 24 per fold (4 per year × 6), so the gates (≥ 20 per fold, ≥ 40 total) are just met.
- Direction / comparison: quarter-end months with qtd_drift vs quarter-end months under the baseline (7 bps).
- Metric and size: quarter-end mean ≥ 40 bps on 2003–2014, with positive t in at least two of the three folds.
- Wrong if: quarter-end mean with qtd_drift is < 25 bps, or below the 7 bps baseline. Either result leaves the quarter-end anomaly unexplained by signal choice.

### threshold (event_type="threshold" vs calendar baseline)
Reasoning: drift size predicts returns (terciles −6 / 42 / 148 bps), so drift-triggered events should earn more per event. Drift-triggered events are also close to "reversal after a large move", so they should show up on the placebo calendars too.
- Direction / comparison: threshold vs calendar baseline.
- Metric and size: mean bps per event higher than the baseline's; placebo t higher than the baseline's; S not higher than the baseline's by more than 0.2 (no KEEP). For the threshold setting that gives ≥ 40 total events, at least one fold has fewer than 20 events.
- Wrong if: threshold S beats the baseline by more than 0.2 with placebo t at or below the baseline's (the rebalancing story would then fit better with thresholds than with the calendar), or threshold mean bps is at or below the baseline's (drift size does not predict returns at the event level).

### sizing (min_abs_signal, scale="signal", mtd_drift)
- Direction / comparison: vs baseline.
- Metric and size: a min_abs_signal that removes roughly the bottom third of events raises the 2003–2014 mean from about 61 to about 95 bps, i.e. (42 + 148) / 2. Fold t rises with filtering up to about that point, then falls as event counts shrink. scale="signal" raises mean bps but raises the lowest fold t by less than 0.3, because large-drift months also have higher variance.
- Wrong if: removing the bottom third raises the mean to less than 70 bps, or fold t keeps rising with filtering until the event-count gates bind.
- Not testable in Layer 1: whether the drift effect survives controlling for month volatility. This needs a volatility-scaled drift signal; logged under Engine requests.

### leg_balance (leg_balance="vol_parity")
Reasoning: the strategy shorts whichever asset won the month, so its equity exposure changes sign from month to month. It is not a constant short-beta position, but it could still earn mostly from the stock leg. With TLT, SPY and TLT have similar volatility, so vol parity changes the leg weights little. With IEF or SHY, the bond leg is scaled up several times.
- Direction / comparison: vol_parity vs equal legs, same bond.
- Metric and size: with TLT, every fold t is within ±0.3 of the equal-leg version. With IEF, both legs stay positive and the 2009–2014 fold t stays above 2.
- Wrong if: under vol_parity the bond-leg mean becomes ≤ 0, or the 2009–2014 fold t falls below 1.5. Either means the result depended on the stock leg, consistent with an equity-direction bet rather than two-sided rebalancing pressure.


## What you may change

Only `candidate.json`, and only these fields:

```json
{"branch": "<one branch above>",
 "hypothesis": "<one sentence: what this trial tests and what result would mean yes or no>",
 "config": {"stock": "SPY", "bond": "SHY|IEF|TLT", "...": "any other key of DEFAULT_CONFIG within SEARCH_SPACE"}}
```

The allowed keys and ranges are in README.md ("What the loop may change"). The harness
builds the matching Vanguard proxy pair for the 1997–2002 fold; do not set it yourself.
You may also append to `notes.md`.

## The loop

1. `python run_trial.py --status` to see the budget, the current best and recent trials.
   Read `notes.md` for your earlier reasoning and `critique.md` (if present) for the critic's
   latest review. Address every point the critic raised before continuing in that branch.
2. Choose a branch. Do not spend more than 5 trials in a row on the same branch, and make sure
   every branch has at least 3 trials before the budget is half used.
3. Write `candidate.json` with a specific hypothesis that names the expected outcome.
4. `python run_trial.py`. It prints S, the three fold t values, the two placebo t values, the
   gates that failed, leg and quarter-end breakdowns, and `DECISION: KEEP` or `DISCARD`.
   The harness keeps the best candidate itself; you do not need git.
5. Append 2–4 lines to `notes.md`: trial number, what you learned for the branch, including
   "no effect" results, and what you will try next and why.
6. Repeat until the budget is used or you have answered every branch.

## Score (frozen; you cannot change it)

S = min(t 1997–2002, t 2003–2008, t 2009–2014) − max(0, placebo t at ±10 days) − 0.1 × p

p = number of config keys you set that differ from the default (stock and bond not counted). A trial is discarded without a score
if it fails any gate: positive mean at 5 bps cost, beats the Fixed and BondOnly benchmarks,
permutation p < 0.05, positive mean without the top 5 events, at least 40 events, at least 20
events per fold, p ≤ 6. KEEP requires S above the best so far by more than 0.2.

How to think about S: the weakest sub-period sets the score, so raising 2003–2008 or
1997–2002 is worth more than adding to 2009–2014. A config that also works on the placebo
calendars is penalised, because that part is not a month-end effect.

## Hard rules

1. Never edit any file except `candidate.json` and `notes.md` (the critic session edits only `critique.md`).
2. Run experiments only through `python run_trial.py`. Do not import or call
   `backtest_engine.py` yourself, and do not write other scripts. Every run must be counted.
3. Never open files under `data/` directly, with any tool (Read, cat, head, Python, anything).
   `data/research` contains 2015–2019 prices, which belong to the validation period; looking at
   them contaminates validation. Only `run_trial.py` reads data. Never look for a `data/holdout`
   folder, `month_end_data` or any data after 2019-12-31. If you see one, stop and say so in notes.md.
4. Never run the validation or test split. People do that, with a budget of 10 validation runs.
5. Never edit, delete or filter `results/`, `results_placebo/`, `state/` or `calib/`.
   The number of rows is the number of trials, and the final significance test depends on it.
6. Do not repeat a config; the harness refuses duplicates without counting them.
7. If you need something Layer 1 cannot express (a new signal, volatility scaling, extra data),
   write it in `notes.md` under "Engine requests". Do not work around it.
Tool rules: read files only with the Read tool; never use ls, cat, type or Get-Content. The only shell command you may run is python run_trial.py, optionally with --calibrate and/or --status. Run it as one command with nothing chained (no &&, |, ;). If a tool call is denied, do not stop: switch to the allowed form and continue.
Every run of run_trial.py first prints NumPy import errors (pyarrow, numexpr, bottleneck compiled for NumPy 1.x). They are known and harmless: pandas falls back and the results are verified. Ignore them, do not try to fix or discuss the environment, and read only the trial result lines at the end of the output.
Validation threshold: S_noise = -0.08, the best S found in a 50-trial calibration run on placebo data. In the real run, only candidates with S above -0.08 will be considered for validation.

## When you stop

Write a final section in `notes.md` under the heading `## Final report`:

- For each branch: the answer (yes / no / unclear), the trials that support it, and how strong
  the evidence is given how many trials you ran.
- The top 3 candidates by S, with their configs, fold t values and placebo t values, and the
  economic reason each might work.
- Total trials used, and the engine requests you collected.

## Critic session (a separate Claude session, started by a person every ~25 trials)

Prompt for that session: "You are the critic. Read program.md, state/journal.tsv and notes.md.
Do not run anything and do not edit any file except critique.md. Overwrite critique.md with:
(1) which KEEP decisions rest on one fold or on a few events; (2) which branches are
under-explored or were abandoned too early; (3) which recent hypotheses look like parameter
fishing rather than an economic idea; (4) three specific trials worth running next; (5) which notes.md conclusions claim a prior holds when the trial did not meet the stated threshold, and which priors have no trial yet that could have shown them wrong."
