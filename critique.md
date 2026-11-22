# critique.md: critic review after trial 242 (harness total 242/300)

Sources: program.md, state/journal.tsv (all rows, KEEP rows checked directly), notes.md (trial entries 1-47 and 220-242, plus the session 7 and session 9 summaries). I did not read every entry between trials 48 and 219. For that stretch I relied on the session summaries and the entry headers. Nothing was run.

## 1. KEEP decisions that rest on one fold or a few events

The journal has four KEEP rows: trials 1, 13, 220 and 222. Trial 1 is the baseline, so it is not a finding. The other three form one family: SPY/IEF, account C, signal offset 6, pre 4-5. None of them is evidence of an effect that holds up.

| trial | S | folds 1997-02 / 2003-08 / 2009-14 | what carries it |
|---|---|---|---|
| 13 (IEF pre5 post3) | 0.45 | 0.74 / 1.00 / 2.82 | 2009-14 only. Ex-top5 is 18.5 of 40.4 bps (46%), so five events carry more than half the mean. The bond leg is 1.6 bps. |
| 220 (IEF pre4 post5) | 0.66 | 0.96 / 1.27 / 2.05 | It beat the 0.2 margin by 0.01. The binding fold is the 1997-02 proxy fold. That fold moved from -0.05 (post2) to 0.96 (post5) with the same signal and entry, just by lengthening the exit. 2009-14 t is 2.05, and ex-top5 is 48% of the mean. |
| 222 (IEF pre5 post5) | 1.02 | 1.22 / 1.29 / 1.80 | S = 1.22 - 0 - 0.2. The jump over trial 13 comes entirely from the proxy fold (0.74 to 1.22) plus a placebo m10 that happened to be negative. No fold is significant. 2009-14 t (1.80) is the lowest in the IEF family. ex-top5 is 44% of the mean. |

Why trial 222 should not be read as a finding:
- Its own neighbours do not reproduce it. Offset 7 gives 0.42 (trial 232). Pre5 post4 gives 0.49. Pre4 post5 gives 0.66. Pre8 offset 9 gives 0.14. The mean is flat at 40-52 bps across all of them. Only the proxy fold and the placebo penalty move S. A 1.02 sitting on a 0.4-0.5 plateau is the lucky edge of the plateau.
- It fails vol_parity (trial 224 loses to BondOnly, mean 23.6). The bond leg is ~1.6 bps, so this is a stock-leg reversal effect and the rebalancing story adds little to it.
- The proxy fold uses Vanguard funds, not ETFs. It is the minimum fold in every KEEP, so S depends most on the fold that has the weakest data. The prior record there is 0.83 (1986-2002) and a literature no-effect before 1997.
- The S_noise of -0.08 is the best of 50 placebo trials. This real run has 242 correlated trials. The comparable noise ceiling for 242 trials is higher than -0.08, and S = 1.02 has not been tested against it.

Event counts per fold are about 72, so a handful of events moves a fold t by 0.3 or more. This is the main reason the S ranking cannot separate 0.45 from 1.02.

## 2. Branches under-explored or abandoned too early

- **Threshold.** It was closed after about ten settings (band 0.02-0.05, trigger_frac 0.5-0.8, hold_days 3-6) on account C only, mostly SPY/TLT. Most settings give fewer than 40 events or negative mean. The economic idea (act only when drift breaches a band) is the cleanest test of rebalancing flow, and "the hypothetical fund fires too rarely" is an engine problem, not an answer. It has not been tried on account A (pressure only, no reversal), where the confound with generic reversal is smallest. It was also never combined with the one filter that lifted the weakest fold.
- **The light drift filter on TLT.** The only evidence that anything lifts the weak early fold is trials 235 and 240 (TLT pre6 post5; min_abs 0, 0.01, 0.015 gives lowest fold 0.61 / 1.13 / 1.21). The notes then stopped ("no further economically motivated test") after two points. It was not tried on the IEF/SHY bases that make up the KEEPs, and 0.005 was tried only on a different base (pre4 offset 7, trial 113). This is the one lead that targets the S bottleneck (the minimum fold) directly. It was abandoned after three sessions of stopping at 3 trials.
- **Sign split (stocks won vs bonds won).** The pressure story is two-sided, but it has been requested and never approximated. min_abs_signal is symmetric. Nothing in the record tells us whether the effect is all "short the winning stock", which would be plain equity short-term reversal.
- **Quarterly.** The finding is "no detectable effect" on 47 events. It is power-limited, and the notes say so, which is right. But the quarter-end gap flips sign across bonds and offsets (TLT 7 vs 88, IEF -2 vs 61 at pre5, SHY and IEF-pre6 about 35 vs 35). That pattern says noise. The follow-up that was run, `months=non_quarter_end` used across about 40 later trials, is an in-sample filter picked after seeing the gap, and it opposes the literature the prior cites (quarter-end should be stronger). Treat every non_quarter_end number as selected.
- **H1 (pressure).** Account A with TLT sits at 2009-14 t 1.8-2.0 (misses ">2" by 0.01 at trial 38). With IEF/SHY the bond leg is ≤ 0. This has been called "inconclusive" or "wrong" for 15+ trials with different windows and offsets, but no trial varies the one thing that would matter, the sign split.
- **Sessions 10-13 stopped at 3-4 trials each**, with the explanation that only engine changes could help. That is fair about vol-scaled drift, per-year counts and per-leg t. But the filter and threshold ideas above need no engine change.
- **No trial examines 2008 on its own.** The 2003-08 fold includes the crisis year. Whether its t of about 1 is driven by 2008 is unanswerable here. It should be an engine request (per-year means).

## 3. Recent hypotheses that look like parameter fishing

- **post_days and offset micro-nudges.** Trials 218-223 (post 4 and 5 on IEF pre4/pre5), the offset 6/7/8/9/10 sweeps (105, 106, 114, 148, 232, 242), and the pre 2/3/4/5/6/8 sweeps repeated on three bonds. The hypothesis text names a prior, but the real purpose is to find where S is highest. Trial 209 was a counted replicate (account B ignores pre_days). Several proposed configs were duplicates.
- **vol_lookback 20/120/250 (118, 124, 134, 154).** There is no economic story for why lookback would matter. These are only a robustness check on a leg weight, and 4 trials were spent on it.
- **Threshold grid.** Bands 0.02/0.025/0.03/0.04/0.05 with trigger_frac 0.5/0.6/0.8 and hold_days 3/5/6 is a grid, not a hypothesis. The conclusion "threshold wrong" says the grid failed.
- **min_abs_signal dose points** at 0.005, 0.01, 0.015, 0.02, 0.03, 0.04 on several bases (113, 108, 235, 240, 125, 78, 121, 133, 144, 174, 188, 199, 210...). The first few were defensible as a dose-response. Past three points per base they are a search for the mean that looks best.
- **The `months=non_quarter_end` re-runs** across every branch (83-104, 155-179). One filter, chosen after seeing 7 vs 88 bps, then re-used 40 times. It multiplies the evidence by apparent replications that all share the same in-sample choice.
- **Chasing the proxy fold.** The post_days change from 3 to 5 (trial 220) was made largely because it lifts 1997-02. That is the reasoning pattern of tuning to the score's binding term, not to an economic mechanism. Its own notes admit the entry did not change.
- **A "KEEP" that was followed by neighbours** is correct practice. Reading the neighbour with the highest S as the "plateau top" is not. The 0.02 margin rule means every trial that beats the best by 0.2 triggers more local search.

What looks like an economic idea: the account A/B/C decomposition (and the clean additivity found in trials 237-238: 37.1 + 52.8 = 89.9 vs C 90.1), the vol_parity robustness test on TLT, the maturity triple, and the dose-response in drift size. These have a stated reason and a stated way to fail.

## 4. Three trials worth running next

Check that none is a duplicate before running. The harness drops duplicates without counting them.

1. **SPY/IEF, account C, pre5 post5, signal offset 6, `min_abs_signal` 0.01.**
   Economic reason: months with almost no month-to-date gap leave rebalancers with nothing to do, so removing them should help if the pressure story is real. On TLT this lifted the weakest fold from 0.61 to 1.13 without the 2009-14 spike. Transfer to the IEF base behind the three KEEPs is the real test. Prediction before running: lowest fold ≥ 1.2, mean 55-70 bps, m10 < 0.5. Kill: lowest fold below 1.0, or m10 > 0.5 (generic reversal after large moves, as in trials 39 and 239).

2. **SPY/TLT, account A (pure pre-month-end pressure), `event_type="threshold"`, band 0.03, trigger_frac 0.5.**
   Economic reason: this is the cleanest test of drift-triggered selling, with no reversal leg to contaminate it. The calendar version of A on TLT earns 30 bps at 2009-14 t about 1.8-2.0. A real rebalancing effect should be stronger when events are chosen by actual drift. Prediction: mean above the calendar A mean (30 bps), at least 40 events. Kill: mean at or below 30 bps, or fewer than 40 events (then the threshold branch is closed for engine reasons, which should be written down as an engine request, not as "prior wrong").

3. **SPY/TLT, account C, pre6 post2, offset 7, `min_abs_signal` 0.01** (the trial 240 base with a short exit).
   Economic reason: the front-loading claim (days 1-2 hold two-thirds or more of the reversal) is the most replicated result in the notes. If it holds, a shorter exit keeps the mean while cutting exposure to generic reversal, so the placebo t should fall. Prediction: mean ≥ 80 bps (90.5 at post5), m10 below the 0.31 of trial 240, 2009-14 t no lower than 2.9. Kill: mean below 70 bps, or m10 above 0.5.

## 5. Notes conclusions where a prior was called "holds" without meeting the threshold, and priors not yet testable

- **H2 timing.** The session-1 tag "holds" was walked back to "inconclusive" at trial 43. Later "holds" tags rely on fixed offset only. At offset 9 on IEF (trial 242) the gap to the best value is 0.55 against a threshold of 0.5, which meets it but barely. The part of the prior that says "highest S at pre 3-5" has never been testable because other pre_days fail gates. It should read "untestable", not "holds".
- **H3.** Account C post1/post2/post3/post5 evidence fits the "days 1-2 = two-thirds" clause. But the "2 to 5 days adds < 10 bps" clause was missed on non_quarter_end (12.9 bps, trials 168-171) and the tag still says "holds". It should be "holds on sign and share, misses on size" for those runs.
- **Sizing.** "Inconclusive" is correct. The 95 bps size clause is met on TLT and missed on IEF (70-79), and the notes say so. Note that every time the filter lifts the mean, the placebo t also rises (0.17 to 0.55 to 1.56 on TLT pre5). The 95 bps figure should not count as evidence for a rebalancing effect.
- **Leg_balance.** "Wrong as written" rests on SHY, which the prior's reasoning never mentioned. The TLT clause misses by 0.02-0.07 in four pairs (46, 229, 236, and borderline 23). A prior with a ±0.3 band that misses by 0.02 should be recorded as a miss, which the notes do, and not repeated again.
- **Priors with no trial that could have shown them wrong:** the volatility-confound clause of the sizing prior ("not testable in Layer 1") and the maturity clause on bond-leg t (the harness does not print it). Neither can be called supported or refuted.

## Standing recommendation

Do not put S = 1.02 forward on its own. If a candidate goes to validation, send one per family and name the claim: (a) the IEF pre5 post5 stock-leg effect, with the plateau noted (S 0.4-0.5 at its neighbours); (b) a TLT profile with both legs positive (trial 219, or 240 if trial 1 above transfers). The validation budget is 10 runs, so pick at most three distinct families.
