"""
run_trial.py - Layer-1 autoresearch harness (the agent runs this; it must not edit it).

Reads candidate.json, evaluates it with the locked backtest_engine.py, computes the
frozen score S, decides KEEP or DISCARD, and appends one row to journal.tsv.

    python run_trial.py               real mode: data/research, counts against TRIAL_BUDGET
    python run_trial.py --calibrate   noise calibration on placebo data (separate state)
    python run_trial.py --status      print budget, best candidate, last 10 trials
    python run_trial.py --lock        (a person) record this file's hash in harness.lock

Score (frozen, see program.md):
    S = min(t_1997_2002, t_2003_2008, t_2009_2014)
        - max(0, t_placebo_p10, t_placebo_m10)
        - 0.1 * p
t_* = Newey-West t (2 lags) of the primary account's net event returns in that
sub-period, by signal date. 1997-2002 uses the Vanguard proxy pair, the rest the ETFs.
p = number of config keys the agent set that differ from the engine default (stock, bond excluded).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import backtest_engine as be  # noqa: E402

# ----------------------------------------------------------------------------- frozen settings
FOLDS = {"t_1997_2002": ("proxy", 1997, 2002),
         "t_2003_2008": ("etf", 2003, 2008),
         "t_2009_2014": ("etf", 2009, 2014)}
MIN_FOLD_EVENTS = 20
MIN_DEV_EVENTS = 40
PLACEBO_DIRS = {"t_plc_p10": "data/placebo_p10", "t_plc_m10": "data/placebo_m10"}
COMPLEXITY_PENALTY = 0.1
MAX_P = 6
KEEP_MARGIN = 0.2
TRIAL_BUDGET = {"real": 300, "calibrate": 50}
BRANCHES = ["H1_pressure", "H2_timing", "H3_reversal", "maturity", "quarterly",
            "threshold", "sizing", "leg_balance"]
PROXY_OF = {"SPY": "VFINX", "SHY": "VFISX", "IEF": "VFITX", "TLT": "VUSTX"}

MODES = {
    "real": {"data": "data/research", "log": "results", "plc_log": "results_placebo",
             "state": "state", "placebo": True},
    # Calibration: the placebo_p10 calendar plays "real" data; the placebo term is off,
    # so S_noise is an upper bound on what the loop can find without any month-end effect.
    "calibrate": {"data": "data/placebo_p10", "log": "calib/results", "plc_log": None,
                  "state": "calib/state", "placebo": False},
}
JOURNAL_COLS = ["trial", "timestamp_utc", "mode", "branch", "hypothesis", "config_json", "config_hash",
                "status", "S", "t_1997_2002", "t_2003_2008", "t_2009_2014", "t_plc_p10", "t_plc_m10", "p",
                "gates_failed", "decision", "best_S_after", "n_events", "mean_bps", "stock_leg_bps",
                "bond_leg_bps", "mean_ex_top5_bps", "quarter_end_bps", "other_months_bps", "perm_p"]


# ----------------------------------------------------------------------------- helpers
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_lock():
    lock = HERE / "harness.lock"
    if lock.exists() and json.loads(lock.read_text())["sha256"] != sha256(Path(__file__)):
        sys.exit("HARNESS INTEGRITY ERROR: run_trial.py differs from harness.lock. "
                 "Do not edit run_trial.py; ask the team to restore it.")


def read_journal(state: Path) -> list[dict]:
    f = state / "journal.tsv"
    if not f.exists():
        return []
    with open(f, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def append_journal(state: Path, row: dict):
    f = state / "journal.tsv"
    new = not f.exists()
    with open(f, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=JOURNAL_COLS, delimiter="\t", extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in JOURNAL_COLS})


def fmt(x, nd=2):
    if isinstance(x, float) and x == float("-inf"):
        return "none yet"
    return "nan" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{nd}f}"


def fold_t(res: dict, year_lo: int, year_hi: int):
    """NW t of the primary account's net event returns with signal year in [lo, hi]."""
    ev = res.get("events")
    if ev is None or len(ev) == 0:
        return float("nan"), 0
    acct = res["config"]["primary_account"]
    col = f"{acct}_net_bps"
    yrs = ev["signal_date"].dt.year
    x = ev.loc[(yrs >= year_lo) & (yrs <= year_hi) & ev["traded"], col].dropna().to_numpy(float)
    if len(x) < MIN_FOLD_EVENTS:
        return float("nan"), len(x)
    return float(be._nw_tstat(x, be.FROZEN["nw_lags"])), len(x)


def complexity(cfg_raw: dict, cfg_norm: dict) -> int:
    """Keys the agent set itself that change the normalized config (stock, bond excluded).
    A signal_offset equal to its default pre_days + 1 is not counted."""
    default = be.validate_config({"stock": cfg_norm["stock"], "bond": cfg_norm["bond"]})
    n = 0
    for k in set(cfg_raw) - {"stock", "bond"}:
        if k == "signal_offset" and cfg_norm.get("pre_days") is not None \
                and cfg_norm[k] == cfg_norm["pre_days"] + be.FROZEN["min_signal_gap_days"]:
            continue
        if cfg_norm.get(k) is not None and cfg_norm.get(k) != default.get(k):
            n += 1
    return n


# ----------------------------------------------------------------------------- main trial
def run(mode: str):
    m = MODES[mode]
    state = HERE / m["state"]
    state.mkdir(parents=True, exist_ok=True)
    journal = read_journal(state)
    used = len(journal)
    if used >= TRIAL_BUDGET[mode]:
        sys.exit(f"BUDGET EXHAUSTED: {used}/{TRIAL_BUDGET[mode]} trials used in {mode} mode. "
                 "Stop searching and write the final report described in program.md.")

    cand = json.loads((HERE / "candidate.json").read_text(encoding="utf-8"))
    hyp, branch, cfg = cand.get("hypothesis", "").strip(), cand.get("branch", ""), dict(cand.get("config", {}))
    if not hyp:
        sys.exit("REFUSED (not counted): candidate.json needs a non-empty 'hypothesis'.")
    if branch not in BRANCHES:
        sys.exit(f"REFUSED (not counted): 'branch' must be one of {BRANCHES}.")
    cfg.setdefault("stock", "SPY")
    if cfg.get("stock") != "SPY" or cfg.get("bond", "IEF") not in ("SHY", "IEF", "TLT"):
        sys.exit("REFUSED (not counted): Layer 1 uses stock SPY and bond SHY, IEF or TLT. "
                 "The harness derives the Vanguard proxy pair itself.")
    try:
        cfg_norm = be.validate_config(cfg)
    except be.ConfigError as exc:
        sys.exit(f"REFUSED (not counted): {exc}")
    chash = be.config_hash(cfg_norm)
    for r in journal:
        if r["config_hash"] == chash:
            sys.exit(f"DUPLICATE (not counted): identical config already tested as trial {r['trial']} "
                     f"(S = {r['S']}, decision {r['decision']}). Propose something different.")

    tag = f"[{branch}] {hyp}"
    row = {"trial": used + 1, "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "mode": mode, "branch": branch, "hypothesis": hyp, "config_hash": chash,
           "config_json": json.dumps({k: v for k, v in cfg_norm.items() if v is not None}, sort_keys=True)}

    # 1. ETF run on the full development split (also gives the gates)
    etf = be.run_experiment(cfg_norm, "development", tag, data_dir=str(HERE / m["data"]), log_dir=str(HERE / m["log"]))
    # 2. proxy run, used only for the 1997-2002 fold
    pcfg = dict(cfg_norm, stock=PROXY_OF[cfg_norm["stock"]], bond=PROXY_OF[cfg_norm["bond"]])
    prx = be.run_experiment(pcfg, "development", tag + " (proxy fold)", data_dir=str(HERE / m["data"]),
                            log_dir=str(HERE / m["log"]))

    gates = []
    s = etf.get("summary") or {}
    if etf["status"] != "ok":
        gates.append(f"etf_status_{etf['status']}")
    if prx["status"] not in ("ok", "insufficient_events"):
        gates.append(f"proxy_status_{prx['status']}")
    if etf["status"] == "ok":
        if not s.get("mean_bps_cost5", -1) > 0: gates.append("cost5")
        if not s.get("sharpe_excess", -9) > s.get("sharpe_fixed", 9): gates.append("beats_fixed")
        if not s.get("sharpe_excess", -9) > s.get("sharpe_bondonly", 9): gates.append("beats_bondonly")
        if not s.get("perm_pvalue", 1) < 0.05: gates.append("permutation")
        if not s.get("mean_ex_top5_bps", -1) > 0: gates.append("concentrated")
        if s.get("n_events", 0) < MIN_DEV_EVENTS: gates.append(f"n_events<{MIN_DEV_EVENTS}")

    folds = {}
    for name, (fam, lo, hi) in FOLDS.items():
        res = prx if fam == "proxy" else etf
        t, n = fold_t(res, lo, hi) if res.get("events") is not None else (float("nan"), 0)
        folds[name] = t
        if not math.isfinite(t):
            gates.append(f"{name}_events<{MIN_FOLD_EVENTS}")
    row.update(folds)

    plc = {}
    if m["placebo"] and etf["status"] == "ok":
        for name, d in PLACEBO_DIRS.items():
            r = be.run_experiment(cfg_norm, "development", tag + f" ({name})", data_dir=str(HERE / d),
                                  log_dir=str(HERE / m["plc_log"]), save_artifacts=False)
            t = (r.get("summary") or {}).get("objective")
            plc[name] = float(t) if t is not None and math.isfinite(t) else 0.0
    row.update(plc)

    p = complexity(cfg, cfg_norm)
    if p > MAX_P:
        gates.append(f"p>{MAX_P}")
    row["p"] = p

    if gates or etf["status"] != "ok":
        S = float("nan")
    else:
        S = min(folds.values()) - max([0.0] + list(plc.values())) - COMPLEXITY_PENALTY * p

    best = json.loads((state / "best.json").read_text()) if (state / "best.json").exists() else None
    best_S = best["S"] if best else float("-inf")
    keep = math.isfinite(S) and S > best_S + KEEP_MARGIN
    if keep:
        (state / "best.json").write_text(json.dumps({"trial": used + 1, "S": S, "branch": branch,
                                                     "hypothesis": hyp, "config": cfg_norm}, indent=2, default=str))
    row.update({"status": etf["status"], "S": None if not math.isfinite(S) else round(S, 4),
                "gates_failed": ",".join(gates), "decision": "KEEP" if keep else "DISCARD",
                "best_S_after": round(S if keep else best_S, 4) if math.isfinite(S if keep else best_S) else None})

    acc = (etf.get("accounts") or {}).get(cfg_norm["primary_account"], {})
    row.update({"n_events": s.get("n_events"), "mean_bps": s.get("mean_event_bps"),
                "stock_leg_bps": s.get("stock_leg_mean_bps"), "bond_leg_bps": s.get("bond_leg_mean_bps"),
                "mean_ex_top5_bps": s.get("mean_ex_top5_bps"), "quarter_end_bps": acc.get("mean_bps_quarter_end"),
                "other_months_bps": acc.get("mean_bps_other_months"), "perm_p": s.get("perm_pvalue")})
    for k in ("mean_bps", "stock_leg_bps", "bond_leg_bps", "mean_ex_top5_bps", "quarter_end_bps",
              "other_months_bps", "perm_p"):
        if isinstance(row[k], float):
            row[k] = round(row[k], 3)
    append_journal(state, row)

    # ---- what the agent sees
    print(f"TRIAL {used + 1}/{TRIAL_BUDGET[mode]} ({mode})  branch={branch}")
    if etf.get("error"):
        print(f"ENGINE: {etf['error'].splitlines()[0]}")
    print(f"S = {fmt(S)}   (best before = {fmt(best_S)}, keep margin {KEEP_MARGIN})")
    print("fold t:  " + "  ".join(f"{k[2:]}={fmt(v)}" for k, v in folds.items()))
    if plc:
        print("placebo t:  " + "  ".join(f"{k[6:]}={fmt(v)}" for k, v in plc.items()))
    print(f"p = {p}   gates failed: {', '.join(gates) or 'none'}")
    if s:
        print(f"dev ETF: n={s.get('n_events')}  mean={fmt(s.get('mean_event_bps'), 1)} bps  "
              f"stock leg={fmt(s.get('stock_leg_mean_bps'), 1)}  bond leg={fmt(s.get('bond_leg_mean_bps'), 1)}  "
              f"ex-top5={fmt(s.get('mean_ex_top5_bps'), 1)}  quarter-end={fmt(acc.get('mean_bps_quarter_end'), 1)}  "
              f"other months={fmt(acc.get('mean_bps_other_months'), 1)}  perm p={fmt(s.get('perm_pvalue'), 3)}")
    print(f"DECISION: {'KEEP (new best)' if keep else 'DISCARD'}")


def status(mode: str):
    state = HERE / MODES[mode]["state"]
    j = read_journal(state)
    print(f"{mode}: {len(j)}/{TRIAL_BUDGET[mode]} trials used")
    if (state / "best.json").exists():
        b = json.loads((state / "best.json").read_text())
        print(f"best: trial {b['trial']}  S={fmt(b['S'])}  [{b['branch']}] {b['hypothesis']}")
    by = {}
    for r in j:
        by[r["branch"]] = by.get(r["branch"], 0) + 1
    print("trials per branch: " + ", ".join(f"{k}={v}" for k, v in sorted(by.items())))
    for r in j[-10:]:
        print(f"  #{r['trial']:>3} {r['decision']:<7} S={r['S'] or 'nan':>7}  [{r['branch']}] {r['hypothesis'][:80]}"
              + (f"  gates: {r['gates_failed']}" if r["gates_failed"] else ""))


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--lock" in args:
        (HERE / "harness.lock").write_text(json.dumps({"sha256": sha256(Path(__file__)),
                                                       "locked_at_utc": datetime.now(timezone.utc).isoformat()}))
        print("harness.lock written")
        sys.exit(0)
    check_lock()
    be.check_engine_lock(require=True)
    mode = "calibrate" if "--calibrate" in args else "real"
    if "--status" in args:
        status(mode)
    else:
        run(mode)
