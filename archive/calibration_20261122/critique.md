# critique.md — critic review after 25 trials

Sources: program.md, calib/state/journal.tsv, notes.md. Nothing was run.

## 0. Problem to settle first
The baseline does not reproduce. program.md says 61 bps, NW t = 2.93 and 2009–2014 t > 2. Trial 1 gives 11.5 bps with fold t of 0.53 / −1.05 / 1.12, ex-top5 of −15, and permutation p = 0.052.

Most of the "prior wrong" verdicts are measured against that 61 bps reference. If the engine or data differ from the earlier runs, those verdicts say nothing about the economics. Before the next trial, the team should log an Engine request in notes.md asking why 2003–2014 shows 11.5 bps here. Possible causes are the exact window, the cost treatment, or the calendar definition.

The journal's `t_plc_p10` and `t_plc_m10` columns are blank in every row. S therefore cannot be checked against the placebo penalty from the journal alone.

## 1. KEEP decisions that rest on one fold or a few events

**Trial 12** (mtd_drift, min_abs 0.01, S = −0.88)
- It rests on one fold. 2009–14 t is 2.22, while 1997–02 is 0.68 and 2003–08 is −0.58.
- It has only 57 events, and ex-top5 is +5.9 bps against a mean of 68.4. About 90% of the mean sits in five events.
- Its sibling at 0.005 (trial 13, 96 events) gave 19.8 bps with no fold above 1.04.
- The same filter on account A (trial 22) again gave 2009–14 t of 2.46 and 2003–08 t of −1.37. The filter selects high-volatility 2008–09 months. It is not evidence of a size effect.
- This KEEP was a placeholder, because the best S was −∞ before it. It should not be treated as a finding.

**Trial 16** (account A, pre5, S = −0.08)
- It is a KEEP only against the −0.88 bar set by trial 12. Its S is still negative.
- The fold t values are 0.12 / 0.57 / 1.32. No fold is above 1.5, and the 1997–02 fold (0.12) sets S.
- Ex-top5 is +4.6 bps against a mean of 21.1. Removing five events removes about 78% of the mean.
- The permutation p of 0.008 is one of 25 looks. Nine trials (16–25) were a second pass over every branch on account A after account C failed. The effective count of looks is closer to 25 than to 1, so the p-value is roughly 0.2 after adjustment. A permutation p below 0.05 has been reached by chance several times already (trials 1, 7, 8 and 15 are close).
- The 1997–02 fold uses Vanguard proxies, so it is a different instrument from the ETF data.

Net: no trial has S > 0, and no ungated fold t is above 1.5 outside the thin-event 2009–14 fold.

## 2. Under-explored or abandoned too early

- **H2 pre_days 8–10 was never tested at a fixed offset.** Trial 4 used so = 11 on account C. It also showed a bond leg of +17.0 bps against +6.1 at pre5, with a stock leg of −9.3. That is a candidate for different timing by leg, and nobody followed it up. The prior's "Wrong if" (best at ≥ 7, or monotone) is therefore untested. The "inconclusive" verdict is right, but it should have been chased.
- **`scale="signal"` was never run**, although it is part of the sizing prior. All sizing evidence is the discrete `min_abs_signal` cut at two points (0.005 and 0.01). The 0.02 level that notes.md said would come next never ran.
- **Unfiltered `mtd_drift` was never run.** Trials 12, 13 and 22 change the signal and the filter together, so the effect of each cannot be separated.
- **Threshold was abandoned after two configs.** The first had 20 events. The second changed band and trigger_frac together to reach the event gate, so the choice was about counts, not economics. `hold_days` was never varied. Trial 11's 2003–08 t of −3.0 is a significant continuation, not noise, and nobody discussed it. The same sign appears in B (trial 6, 2003–08 t = −2.5). "Prior wrong" is too strong for a branch with one usable config. "Inconclusive" fits better.
- **The maturity verdict is made on means, not on the quantity named in the prior.** The Wrong-if condition names S and bond-leg t. The journal has no bond-leg t, and S is undefined for six of the seven maturity-related rows. The ordering TLT > IEF > SHY in bps is consistent across accounts, but the differences (6.1 / −3.7 / −7.7) sit inside noise. That is a duration-scaling hint, not a "wrong".
- **`leg_balance` was never run on account A**, which is the only configuration with a broad-based positive pattern.
- **`months` was only "all" or "quarter_end".** The complement (non-quarter-end months) and `target_stock_weight` were never varied. The quarter-end anomaly is still unexplained, and the A and C numbers disagree (23.5 and 21.2 baseline, but 1.6 and −5.7 with qtd_drift).
- **H3 on account B was run at post 2 and post 5 only.** Day-by-day decomposition was never obtained. The notes call this a limitation, but post 1 and post 3 on B were never added.

## 3. Recent hypotheses that look like parameter fishing

- **Trials 16–25 as a block.** After every account-C prior failed, each was re-run on account A. The stated reason, "to avoid the reversal leg", is reasonable once. Applied to nine trials, it gives each branch a second draw. The pass that produced the best S was a re-run of the failed baseline, not a new idea.
- **Trial 22.** It repeats trial 12's filter on account A. It is a second draw on the same idea and produced the same single-fold pattern.
- **Trial 13.** The 0.005 threshold was picked so that "the bottom third is removed", to match the prior's 95 bps. It is aimed at the prior's number, not at an economic mechanism.
- **Trial 11.** band = 0.02 and trigger_frac = 0.5 were chosen because they cleared the 40-event gate. p = 4 also pays a larger score penalty.
- **Trials 17–19.** The signal_offset 7 sweep is better motivated, since it holds information fixed. But it changes two things relative to trial 16 (offset and pre_days), and trial 4's offset of 11 is confounded in the same way. Mean differences of 5 / 17 / 10 bps with every fold t below 1.5 were read as "peak at 5". That is a shape read from noise.
- **Trials 14 and 15.** vol_parity on TLT and on IEF is an economic idea, and the TLT result is informative. Judging the IEF trial against "2009–14 t > 2" was not realistic, because the TLT baseline never reached it.

## 4. Three trials worth running next

1. **Account A, TLT, pre_days = 8, signal_offset = 9 (everything else default).**
   *Economic reason:* trial 4 hinted that the bond leg is stronger 8 days out (+17 bps) while the stock leg is negative. Bond-sleeve and liability-driven rebalancers may trade earlier than equity sleeves. This is the one H2 comparison that can trigger the prior's "Wrong if" (best at ≥ 7). The comparison is pre5 at so = 9, so a follow-up pre5/so9 run keeps information fixed.

2. **Account A, TLT, `signal="mtd_drift"`, `min_abs_signal=0` (no filter).**
   *Economic reason:* a rebalancer computes drift from its target weight, not a raw return difference. This trial uses the same 143 events as trial 16 but a different signal, so it separates the signal definition from the filter that cut events in trials 12 and 22. If it is no better than trial 16, the 57-event result was purely a selection effect. If it is better, a 0.02 filter and `scale="signal"` become worth running.

3. **Account A, TLT, `scale="signal"`, signal `mtd_return_diff`.**
   *Economic reason:* the dollars a fund must trade scale with its drift, so expected pressure should be continuous in drift. This uses all 143 events and avoids the event-count shrinkage that made `min_abs_signal` unreliable. It also tests whether the large-drift months simply carry more variance. The sizing prior predicts a lift in mean bps but less than 0.3 in the lowest fold t. A lift above that would be new information.

Not a trial, but needed: an Engine request for a direction or sign option. Both the threshold and B trials show stable negative t values in 2003–08 (−3.0 and −2.5), which suggests continuation. Layer 1 cannot express a sign flip.

## 5. Notes.md conclusions vs the stated thresholds (from program.md)

- **H1 (trial 16):** "wrong on the letter" is correct. 2009–14 t of 1.32 is below 1.5.
- **Sizing (trials 12, 13, 22):** the near-miss at 68.4 was correctly not rounded up. But the prior's test (removing the bottom third) was effectively run once, in trial 13, at 19.8 bps. Trial 12's 57 events removes about 60% of events, not a third.
- **Maturity:** the verdict "wrong" is on means, not on S or bond-leg t as written. It should read "wrong on bps ordering, inconclusive on t".
- **Threshold:** "wrong" rests on a single usable config. "Inconclusive" is fairer.
- **H2:** "inconclusive" is right, but "not contradicted" in trial 20 is generous. No fold t reaches 1.5, and pre8–10 was not tested at a fixed offset.
- **Priors with no trial yet that could show them wrong:**
  - H2's 8–10 clause.
  - Maturity's SHY "bond-leg t < 1 in every fold". Bond-leg t is not available from the journal.
  - Leg_balance on account A.
  - H3's day-by-day split (needs post 1, 3 and 4 on B).
  - Quarterly's "positive t in at least two folds", which was tested only with n = 47 events and fewer than 20 per fold in places.

None of the notes.md conclusions claims a prior holds. The risk runs the other way: priors are marked wrong in cases where the data cannot say.
