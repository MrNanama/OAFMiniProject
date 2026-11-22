"""
backtest_engine.py
==================

Backtest engine for the month-end stock–bond rebalancing project.

One file, no dependencies beyond numpy and pandas. It is meant to be called by
an automated research loop through a single entry point:

    from backtest_engine import run_experiment
    result = run_experiment(config, split="development",
                            hypothesis="IEF vs TLT: is the pressure stronger for long duration?")

Read README.md before changing anything. In short:

* Section 1 (FROZEN, SPLITS, INSTRUMENTS) and everything below
  "ENGINE INTERNALS" are fixed. The research loop may only change the keys in
  DEFAULT_CONFIG, within the ranges in SEARCH_SPACE.
* The research loop reads data from the research folder (dates <= RESEARCH_END).
  The holdout folder is read only by run_final_test().
* Every call to run_experiment() is logged to results/results.csv, including
  failed and refused runs. The number of logged trials feeds the Deflated
  Sharpe Ratio in selection_report().

Command line:

    python backtest_engine.py selftest
    python backtest_engine.py lock
    python backtest_engine.py prepare --raw month_end_data
    python backtest_engine.py run --config cfg.json --split development --hypothesis "..."
    python backtest_engine.py grid
    python backtest_engine.py report
    python backtest_engine.py final --config cfg.json --hypothesis "..."
    python backtest_engine.py package
    python backtest_engine.py synthetic --out synthetic_data
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import shutil
import sys
import tempfile
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

ENGINE_VERSION = "1.0.0"

# =============================================================================
# 1. FROZEN SETTINGS. The research loop must not change anything in this
#    section. Changing it changes the engine hash and invalidates comparisons
#    with earlier results.
# =============================================================================

FROZEN = {
    "initial_capital": 1_000_000.0,
    "cost_bps": 3.0,                 # one-way cost per traded notional, both legs
    "borrow_rate": 0.01,             # annual borrow fee on short notional
    "borrow_day_count": 365,         # calendar days, weekends included
    "rf_day_count": 360,             # T-bill convention for cash interest
    "cash_earns_rf": True,           # cash and short proceeds earn the risk-free rate
    "execution": "close",            # all trades at the close of the decision day
    "min_signal_gap_days": 1,        # signal close must be >= 1 trading day before entry close
    "gross_exposure": 1.0,           # |stock weight| + |bond weight| per unit signal
    "max_signal_leverage": 2.0,      # cap on gross when scale = "signal"
    "min_vol_history": 20,           # minimum trailing days for vol_parity weights
    "cost_grid_bps": [0.0, 1.0, 3.0, 5.0, 10.0],
    "bootstrap_block": 6,            # consecutive events per bootstrap block
    "bootstrap_reps": 2000,
    "permutation_reps": 2000,
    "nw_lags": 2,                    # Newey-West lags for event-level t-stats
    "random_seed": 12345,
    "min_events": 24,                # fewer events -> status "insufficient_events"
    "validation_budget": 10,         # max logged validation runs
    "annualization_days": 252,
    "ret_check_tol_bps": 5.0,
    "max_pre_plus_post": 15,
    "max_hold_plus_post": 20,
}

# Event belongs to a split if signal_date >= start and final exit date <= end.
SPLITS = {
    "development": (None, "2014-12-31"),
    "validation": ("2015-01-01", "2019-12-31"),
    "test": ("2020-01-01", None),
}
RESEARCH_END = "2019-12-31"

INSTRUMENTS = {
    "SPY":   {"family": "etf",   "role": "stock", "desc": "SPDR S&P 500 ETF"},
    "EFA":   {"family": "etf",   "role": "stock", "desc": "iShares MSCI EAFE ETF (stale-price risk)"},
    "SHY":   {"family": "etf",   "role": "bond",  "desc": "iShares 1-3 Year Treasury ETF"},
    "IEF":   {"family": "etf",   "role": "bond",  "desc": "iShares 7-10 Year Treasury ETF"},
    "TLT":   {"family": "etf",   "role": "bond",  "desc": "iShares 20+ Year Treasury ETF"},
    "VFINX": {"family": "proxy", "role": "stock", "desc": "Vanguard 500 Index (return proxy)"},
    "VFISX": {"family": "proxy", "role": "bond",  "desc": "Vanguard Short-Term Treasury (return proxy)"},
    "VFITX": {"family": "proxy", "role": "bond",  "desc": "Vanguard Intermediate-Term Treasury (return proxy)"},
    "VUSTX": {"family": "proxy", "role": "bond",  "desc": "Vanguard Long-Term Treasury (return proxy)"},
}

# =============================================================================
# 2. STRATEGY CONFIGURATION. These are the only knobs the research loop may
#    turn. Unknown keys are rejected.
# =============================================================================

DEFAULT_CONFIG = {
    "stock": "SPY",
    "bond": "IEF",
    "event_type": "month_end",        # month_end | threshold
    "signal": "mtd_return_diff",      # mtd_return_diff | mtd_drift | qtd_drift | threshold_drift
    "months": "all",                  # all | quarter_end | non_quarter_end   (month_end only)
    "target_stock_weight": 0.6,       # hypothetical fund target, used by drift signals and regressions
    "pre_days": 3,                    # entry at close of trading day -pre_days (day 0 = last day of month)
    "signal_offset": None,            # signal at close of day -signal_offset; None -> pre_days + 1
    "post_days": 3,                   # reversal leg exits at close of day +post_days of next month
    "min_abs_signal": 0.0,            # trade only if |signal| >= this (signal units)
    "leg_balance": "dollar",          # dollar (50/50) | vol_parity (equal ex-ante leg vol)
    "vol_lookback": 60,               # trailing days for vol_parity
    "scale": "fixed",                 # fixed | signal
    "signal_scale": 0.02,             # gross = min(|signal| / signal_scale, max_signal_leverage)
    "band": 0.05,                     # threshold events: hypothetical fund rebalances at |drift| >= band
    "trigger_frac": 0.8,              # threshold events: trade when |drift| >= trigger_frac * band
    "hold_days": 3,                   # threshold events: pressure leg length
    "primary_account": "C",           # A | B | C: account whose results define the objective
}

SEARCH_SPACE = {
    "stock": {"type": "choice", "values": ["SPY", "EFA", "VFINX"]},
    "bond": {"type": "choice", "values": ["SHY", "IEF", "TLT", "VFISX", "VFITX", "VUSTX"]},
    "event_type": {"type": "choice", "values": ["month_end", "threshold"]},
    "signal": {"type": "choice", "values": ["mtd_return_diff", "mtd_drift", "qtd_drift", "threshold_drift"]},
    "months": {"type": "choice", "values": ["all", "quarter_end", "non_quarter_end"]},
    "target_stock_weight": {"type": "choice", "values": [0.5, 0.6, 0.7]},
    "pre_days": {"type": "int", "min": 1, "max": 10},
    "signal_offset": {"type": "int", "min": 2, "max": 15},
    "post_days": {"type": "int", "min": 0, "max": 10},
    "min_abs_signal": {"type": "float", "min": 0.0, "max": 0.2},
    "leg_balance": {"type": "choice", "values": ["dollar", "vol_parity"]},
    "vol_lookback": {"type": "int", "min": 20, "max": 250},
    "scale": {"type": "choice", "values": ["fixed", "signal"]},
    "signal_scale": {"type": "float", "min": 0.001, "max": 0.2},
    "band": {"type": "float", "min": 0.02, "max": 0.15},
    "trigger_frac": {"type": "float", "min": 0.5, "max": 1.0},
    "hold_days": {"type": "int", "min": 1, "max": 10},
    "primary_account": {"type": "choice", "values": ["A", "B", "C"]},
}

# Keys that define the "timing neighbourhood" used by selection_report().
TIMING_KEYS = ["pre_days", "post_days", "signal_offset", "hold_days"]

# =============================================================================
# ENGINE INTERNALS. Do not modify from the research loop.
# =============================================================================


class ConfigError(ValueError):
    """Config outside SEARCH_SPACE or inconsistent."""


class DataAccessError(RuntimeError):
    """Attempt to read data the caller is not allowed to see."""


class EngineIntegrityError(RuntimeError):
    """Engine source does not match engine.lock."""


ACCOUNTS = ["A", "B", "C", "Fixed", "BondOnly"]
ENGINE_FILE = Path(__file__).resolve()
LOCK_FILE = ENGINE_FILE.with_name("engine.lock")


# ----------------------------------------------------------------------------
# Hashing and engine integrity
# ----------------------------------------------------------------------------

def _sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def engine_sha256() -> str:
    return _sha256_file(ENGINE_FILE)


def write_engine_lock() -> str:
    """Record the current engine hash. Run once by the backtest owner after review."""
    sha = engine_sha256()
    LOCK_FILE.write_text(json.dumps({
        "engine_version": ENGINE_VERSION,
        "engine_sha256": sha,
        "locked_at_utc": datetime.now(timezone.utc).isoformat(),
    }, indent=2), encoding="utf-8")
    return sha


def check_engine_lock(require: bool = False) -> bool:
    """Return True if a lock exists and matches. Raise if it exists and does not match."""
    if not LOCK_FILE.exists():
        if require:
            raise EngineIntegrityError("engine.lock missing; run `python backtest_engine.py lock` after review.")
        return False
    locked = json.loads(LOCK_FILE.read_text(encoding="utf-8"))["engine_sha256"]
    if locked != engine_sha256():
        raise EngineIntegrityError(
            "backtest_engine.py differs from engine.lock. The engine was modified after it was locked. "
            "Restore the locked version, or have the backtest owner review the change and re-lock.")
    return True


def config_hash(cfg: dict) -> str:
    payload = json.dumps(cfg, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# ----------------------------------------------------------------------------
# Config validation
# ----------------------------------------------------------------------------

def validate_config(config: dict) -> dict:
    """Return a normalized copy of config, or raise ConfigError.

    Normalization fills defaults, resolves signal_offset, and sets keys that
    have no effect for the chosen options to None, so that equivalent configs
    get the same hash (needed for honest trial counting).
    """
    if not isinstance(config, dict):
        raise ConfigError("config must be a dict")
    unknown = set(config) - set(DEFAULT_CONFIG)
    if unknown:
        frozen_hit = unknown & set(FROZEN)
        msg = f"unknown config keys: {sorted(unknown)}."
        if frozen_hit:
            msg += f" {sorted(frozen_hit)} are FROZEN engine settings and cannot be set per experiment."
        raise ConfigError(msg)

    cfg = dict(DEFAULT_CONFIG)
    for k, v in config.items():
        if v is not None:
            cfg[k] = v

    for key, spec in SEARCH_SPACE.items():
        v = cfg[key]
        if v is None:
            if key == "signal_offset":
                continue
            raise ConfigError(f"{key} cannot be None")
        if spec["type"] == "choice":
            if v not in spec["values"]:
                raise ConfigError(f"{key}={v!r} not in {spec['values']}")
        elif spec["type"] == "int":
            if isinstance(v, bool) or not isinstance(v, (int, np.integer)) or not (spec["min"] <= v <= spec["max"]):
                raise ConfigError(f"{key}={v!r} must be an int in [{spec['min']}, {spec['max']}]")
            cfg[key] = int(v)
        elif spec["type"] == "float":
            if isinstance(v, bool) or not isinstance(v, (int, float, np.floating, np.integer)):
                raise ConfigError(f"{key}={v!r} must be a number")
            v = float(v)
            if not (spec["min"] <= v <= spec["max"]) or not math.isfinite(v):
                raise ConfigError(f"{key}={v!r} must be in [{spec['min']}, {spec['max']}]")
            cfg[key] = round(v, 10)

    s_meta, b_meta = INSTRUMENTS[cfg["stock"]], INSTRUMENTS[cfg["bond"]]
    if s_meta["role"] != "stock" or b_meta["role"] != "bond":
        raise ConfigError("stock must be a stock instrument and bond a bond instrument")
    if s_meta["family"] != b_meta["family"]:
        raise ConfigError(f"stock ({cfg['stock']}, {s_meta['family']}) and bond ({cfg['bond']}, "
                          f"{b_meta['family']}) must come from the same family (etf or proxy)")

    if cfg["event_type"] == "month_end":
        if cfg["signal"] == "threshold_drift":
            raise ConfigError("signal threshold_drift requires event_type threshold")
        if cfg["signal_offset"] is None:
            cfg["signal_offset"] = cfg["pre_days"] + FROZEN["min_signal_gap_days"]
        if cfg["signal_offset"] < cfg["pre_days"] + FROZEN["min_signal_gap_days"]:
            raise ConfigError(
                f"signal_offset ({cfg['signal_offset']}) must be >= pre_days + "
                f"{FROZEN['min_signal_gap_days']} ({cfg['pre_days'] + FROZEN['min_signal_gap_days']}): "
                "the signal must be known at least one close before entry")
        if cfg["pre_days"] + cfg["post_days"] > FROZEN["max_pre_plus_post"]:
            raise ConfigError(f"pre_days + post_days must be <= {FROZEN['max_pre_plus_post']}")
        cfg["band"] = cfg["trigger_frac"] = cfg["hold_days"] = None
    else:
        if cfg["signal"] != "threshold_drift":
            raise ConfigError("event_type threshold requires signal threshold_drift")
        if cfg["months"] != "all":
            raise ConfigError("months filter applies only to event_type month_end")
        if cfg["hold_days"] + cfg["post_days"] > FROZEN["max_hold_plus_post"]:
            raise ConfigError(f"hold_days + post_days must be <= {FROZEN['max_hold_plus_post']}")
        cfg["pre_days"] = cfg["signal_offset"] = None
        cfg["months"] = "all"

    if cfg["primary_account"] in ("B", "C") and cfg["post_days"] == 0:
        raise ConfigError("primary_account B or C needs post_days >= 1")
    if cfg["leg_balance"] == "dollar":
        cfg["vol_lookback"] = None
    if cfg["scale"] == "fixed":
        cfg["signal_scale"] = None
    return cfg


# ----------------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------------

class MarketData:
    """Loaded, checked market data. Construct with load_market_data()."""

    def __init__(self, panel, rf, calendar, file_hashes, data_dir, warnings):
        self.panel = panel            # ticker -> DataFrame[close, adj, dist, split]
        self.rf = rf                  # Series: annual decimal rate by date
        self.calendar = calendar      # DatetimeIndex of NYSE sessions or None
        self.file_hashes = file_hashes
        self.data_dir = str(data_dir)
        self.warnings = list(warnings)
        joined = json.dumps(file_hashes, sort_keys=True).encode("utf-8")
        self.data_hash = hashlib.sha256(joined).hexdigest()[:16]
        dates = [df.index.max() for df in panel.values()]
        self.max_date = max(dates) if dates else None


def _read_price_csv(path: Path, warnings: list) -> pd.DataFrame:
    raw = pd.read_csv(path)
    date_col = "Date" if "Date" in raw.columns else raw.columns[0]
    raw[date_col] = pd.to_datetime(raw[date_col]).dt.normalize()
    raw = raw.set_index(date_col).sort_index()
    for col in ["Close", "Adj Close"]:
        if col not in raw.columns:
            raise DataAccessError(f"{path.name}: missing column {col}")
    if raw.index.has_duplicates:
        raise DataAccessError(f"{path.name}: duplicate dates")
    out = pd.DataFrame(index=raw.index)
    out["close"] = pd.to_numeric(raw["Close"], errors="coerce")
    out["adj"] = pd.to_numeric(raw["Adj Close"], errors="coerce")
    zeros = pd.Series(0.0, index=raw.index)
    dist = pd.to_numeric(raw["Dividends"], errors="coerce").fillna(0.0) if "Dividends" in raw.columns else zeros
    if "Capital Gains" in raw.columns:
        dist = dist + pd.to_numeric(raw["Capital Gains"], errors="coerce").fillna(0.0)
    out["dist"] = dist
    out["split"] = (pd.to_numeric(raw["Stock Splits"], errors="coerce").fillna(0.0)
                    if "Stock Splits" in raw.columns else zeros)

    bad = out[["close", "adj"]].isna().any(axis=1)
    if bad.any():
        warnings.append(f"{path.name}: dropped {int(bad.sum())} rows with missing Close/Adj Close")
        out = out[~bad]
    if (out[["close", "adj"]] <= 0).any().any():
        raise DataAccessError(f"{path.name}: non-positive prices")
    if (out["split"] != 0).any():
        warnings.append(f"{path.name}: {int((out['split'] != 0).sum())} split events; "
                        "engine assumes Close and Dividends are split-adjusted (Yahoo convention)")

    r_cash = (out["close"] + out["dist"]) / out["close"].shift(1) - 1
    r_adj = out["adj"] / out["adj"].shift(1) - 1
    diff = ((r_cash - r_adj).abs() * 1e4).iloc[1:]
    n_bad = int((diff > FROZEN["ret_check_tol_bps"]).sum())
    if len(diff) and n_bad > 0.01 * len(diff):
        warnings.append(f"{path.name}: {n_bad} days where Close+distribution return differs from "
                        f"Adj Close return by > {FROZEN['ret_check_tol_bps']} bps (max {diff.max():.1f} bps)")
    return out


def load_market_data(data_dir, tickers=None, allow_beyond_research: bool = False) -> MarketData:
    """Load <TICKER>_daily.csv, rf_daily.csv and trading_calendar.csv from data_dir.

    Raises DataAccessError if any file contains dates after RESEARCH_END and
    allow_beyond_research is False. Only run_final_test() sets it to True.
    """
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        raise DataAccessError(f"data directory not found: {data_dir}")
    warnings, panel, hashes = [], {}, {}
    wanted = set(tickers) if tickers else set(INSTRUMENTS)
    for t in sorted(wanted):
        path = data_dir / f"{t}_daily.csv"
        if not path.exists():
            if tickers:
                raise DataAccessError(f"missing data file {path}")
            continue
        hashes[path.name] = _sha256_file(path)
        panel[t] = _read_price_csv(path, warnings)
    if not panel:
        raise DataAccessError(f"no <TICKER>_daily.csv files in {data_dir}")

    rf_path = data_dir / "rf_daily.csv"
    if rf_path.exists():
        hashes[rf_path.name] = _sha256_file(rf_path)
        rf_raw = pd.read_csv(rf_path)
        rf = pd.Series(pd.to_numeric(rf_raw["rf_annual"], errors="coerce").to_numpy(),
                       index=pd.to_datetime(rf_raw["Date"]).dt.normalize()).dropna().sort_index()
        rf = rf[~rf.index.duplicated(keep="last")]
    else:
        rf = pd.Series(dtype=float)
        warnings.append("rf_daily.csv missing: cash earns 0 and excess returns equal total returns")

    cal_path = data_dir / "trading_calendar.csv"
    calendar = None
    if cal_path.exists():
        hashes[cal_path.name] = _sha256_file(cal_path)
        cal = pd.read_csv(cal_path)
        col = "Date" if "Date" in cal.columns else cal.columns[0]
        calendar = pd.DatetimeIndex(pd.to_datetime(cal[col]).dt.normalize()).sort_values()
    else:
        warnings.append("trading_calendar.csv missing: the last month in the data is always dropped")

    md = MarketData(panel, rf, calendar, hashes, data_dir, warnings)
    if not allow_beyond_research:
        limit = pd.Timestamp(RESEARCH_END)
        latest = [md.max_date]
        if len(rf):
            latest.append(rf.index.max())
        if calendar is not None and len(calendar):
            latest.append(calendar.max())
        if max(latest) > limit:
            raise DataAccessError(
                f"{data_dir} contains dates after {RESEARCH_END}. The research loop must read the research "
                "folder created by `python backtest_engine.py prepare`, not the raw download.")
    return md


def prepare_split_dirs(raw_dir, research_dir="data/research", holdout_dir="data/holdout") -> dict:
    """Write research data (dates <= RESEARCH_END) and holdout data (all dates).

    Give the research loop access to research_dir only. Isolation is by
    file location: it holds only if the research agent cannot read holdout_dir.
    """
    raw_dir, research_dir, holdout_dir = Path(raw_dir), Path(research_dir), Path(holdout_dir)
    research_dir.mkdir(parents=True, exist_ok=True)
    holdout_dir.mkdir(parents=True, exist_ok=True)
    limit = pd.Timestamp(RESEARCH_END)
    manifest = {"research": {}, "holdout": {}, "research_end": RESEARCH_END}
    for path in sorted(raw_dir.glob("*.csv")):
        shutil.copy2(path, holdout_dir / path.name)
        manifest["holdout"][path.name] = _sha256_file(holdout_dir / path.name)
        df = pd.read_csv(path)
        if "Date" not in df.columns:
            continue  # summary files such as data_check.csv stay in the holdout folder only
        dates = pd.to_datetime(df["Date"].astype(str).str[:10], format="%Y-%m-%d", errors="coerce")
        if dates.notna().all():
            df = df[dates <= limit]
            df.to_csv(research_dir / path.name, index=False)
            manifest["research"][path.name] = _sha256_file(research_dir / path.name)
    meta = raw_dir / "metadata.json"
    if meta.exists():
        shutil.copy2(meta, holdout_dir / "metadata.json")
    for d, key in ((research_dir, "research"), (holdout_dir, "holdout")):
        (d / "manifest.json").write_text(json.dumps({"files": manifest[key], "research_end": RESEARCH_END},
                                                    indent=2), encoding="utf-8")
    return manifest


# ----------------------------------------------------------------------------
# Pair construction and event schedule
# ----------------------------------------------------------------------------

def _build_pair(md: MarketData, stock: str, bond: str, warnings: list) -> pd.DataFrame:
    for t in (stock, bond):
        if t not in md.panel:
            raise DataAccessError(f"no data loaded for {t}")
    s, b = md.panel[stock], md.panel[bond]
    idx = s.index.intersection(b.index)
    if len(idx) < 300:
        raise DataAccessError(f"{stock}/{bond}: only {len(idx)} common dates")
    lo, hi = idx.min(), idx.max()
    one_side = s.index[(s.index >= lo) & (s.index <= hi)].symmetric_difference(
        b.index[(b.index >= lo) & (b.index <= hi)])
    if len(one_side):
        warnings.append(f"{stock}/{bond}: {len(one_side)} dates inside the common range exist for only one "
                        "instrument and were dropped")
    if md.calendar is not None:
        expected = md.calendar[(md.calendar >= lo) & (md.calendar <= hi)]
        missing = expected.difference(idx)
        if len(missing):
            warnings.append(f"{stock}/{bond}: {len(missing)} NYSE sessions missing in the common range "
                            f"(first: {missing[0].date()})")
    pair = pd.DataFrame(index=idx)
    for tag, src in (("s", s), ("b", b)):
        pair[f"{tag}_close"] = src.loc[idx, "close"].to_numpy()
        pair[f"{tag}_adj"] = src.loc[idx, "adj"].to_numpy()
        pair[f"{tag}_dist"] = src.loc[idx, "dist"].to_numpy()
    rf = md.rf.reindex(md.rf.index.union(idx)).ffill().reindex(idx) if len(md.rf) else pd.Series(0.0, index=idx)
    pair["rf"] = rf.fillna(0.0).to_numpy() if FROZEN["cash_earns_rf"] else 0.0
    days = pd.Series(idx).diff().dt.days.fillna(0).to_numpy()
    pair["dt_days"] = days
    return pair


def _drift(w0: float, r_s: float, r_b: float) -> float:
    """Stock weight minus target after returns r_s, r_b, starting from target w0."""
    vs, vb = w0 * (1 + r_s), (1 - w0) * (1 + r_b)
    return vs / (vs + vb) - w0


def _leg_weights(pair: pd.DataFrame, sig_pos: int, cfg: dict):
    """Return (w_stock, w_bond) with w_stock + w_bond = 1, or None if not computable."""
    if cfg["leg_balance"] == "dollar":
        return 0.5, 0.5
    lookback = cfg["vol_lookback"]
    start = max(1, sig_pos - lookback + 1)
    if sig_pos - start + 1 < FROZEN["min_vol_history"]:
        return None
    sa = pair["s_adj"].to_numpy()[start - 1: sig_pos + 1]
    ba = pair["b_adj"].to_numpy()[start - 1: sig_pos + 1]
    vs = np.std(np.diff(sa) / sa[:-1], ddof=1)
    vb = np.std(np.diff(ba) / ba[:-1], ddof=1)
    if not (vs > 0 and vb > 0):
        return None
    return vb / (vs + vb), vs / (vs + vb)


def _gross(cfg: dict, x: float) -> float:
    if cfg["scale"] == "fixed":
        return FROZEN["gross_exposure"]
    return FROZEN["gross_exposure"] * min(abs(x) / cfg["signal_scale"], FROZEN["max_signal_leverage"])


def _event_row(pair, cfg, eid, sig, entry, mid, exit_, x, drift_value, r_s_sig, r_b_sig, weights):
    dates = pair.index
    ws, wb = weights
    traded = (x != 0) and (abs(x) >= cfg["min_abs_signal"])
    d = int(np.sign(x)) if traded else 0
    return {
        "event_id": eid,
        "signal_date": dates[sig], "entry_date": dates[entry], "mid_date": dates[mid], "exit_date": dates[exit_],
        "sig_pos": sig, "entry_pos": entry, "mid_pos": mid, "exit_pos": exit_,
        "month": dates[mid].strftime("%Y-%m"),
        "quarter_end": dates[mid].month in (3, 6, 9, 12),
        "signal_value": x, "drift_value": drift_value,
        "stock_ret_to_signal": r_s_sig, "bond_ret_to_signal": r_b_sig,
        "stock_led": r_s_sig > r_b_sig,
        "direction": d,            # +1: short stock / long bond (pressure when stocks overweight)
        "traded": traded,
        "w_stock": ws, "w_bond": wb,
        "gross": _gross(cfg, x) if traded else 0.0,
    }


def _month_end_events(pair: pd.DataFrame, md: MarketData, cfg: dict, warnings: list) -> pd.DataFrame:
    dates = pair.index
    n = len(dates)
    sa, ba = pair["s_adj"].to_numpy(), pair["b_adj"].to_numpy()
    periods = dates.to_period("M")
    pos = pd.Series(np.arange(n), index=dates)
    last_pos = pos.groupby(periods).max()
    months = list(last_pos.index)

    confirmed = set()
    if md.calendar is not None:
        cal = md.calendar
        cal_last = pd.Series(cal, index=cal).groupby(cal.to_period("M")).max()
        for m in months:
            if m in cal_last.index and dates[last_pos[m]] == cal_last[m]:
                confirmed.add(m)
        n_unconf = len(months) - len(confirmed)
        if n_unconf > 1:
            warnings.append(f"{n_unconf} months whose last data date is not the NYSE month-end were skipped")
    else:
        confirmed = set(months[:-1])

    w0 = cfg["target_stock_weight"]
    rows = []
    for k in range(1, len(months)):
        m, prev = months[k], months[k - 1]
        if m not in confirmed or prev not in confirmed or (m - prev).n != 1:
            continue
        me, prev_me = int(last_pos[m]), int(last_pos[prev])
        entry = me - cfg["pre_days"]
        sig = me - cfg["signal_offset"]
        exit_ = me + cfg["post_days"]
        if sig <= prev_me or entry <= sig or exit_ >= n:
            continue
        if cfg["post_days"] > 0:
            nxt = dates[exit_].to_period("M")
            if nxt != m + 1 or exit_ > int(last_pos.get(nxt, -1)):
                continue
        quarter_end = m.month in (3, 6, 9, 12)
        if cfg["months"] == "quarter_end" and not quarter_end:
            continue
        if cfg["months"] == "non_quarter_end" and quarter_end:
            continue

        r_s = sa[sig] / sa[prev_me] - 1
        r_b = ba[sig] / ba[prev_me] - 1
        mtd_drift = _drift(w0, r_s, r_b)
        if cfg["signal"] == "qtd_drift":
            q_months = [mm for mm in months[:k] if mm.month in (3, 6, 9, 12)]
            if not q_months or q_months[-1] not in confirmed:
                continue
            anchor = int(last_pos[q_months[-1]])
            if (m - q_months[-1]).n > 3:
                continue
            rq_s, rq_b = sa[sig] / sa[anchor] - 1, ba[sig] / ba[anchor] - 1
            drift_value = _drift(w0, rq_s, rq_b)
            x = drift_value
        else:
            drift_value = mtd_drift
            x = (r_s - r_b) if cfg["signal"] == "mtd_return_diff" else mtd_drift
        weights = _leg_weights(pair, sig, cfg)
        if weights is None:
            continue
        rows.append(_event_row(pair, cfg, len(rows), sig, entry, me, exit_, x, drift_value, r_s, r_b, weights))
    return pd.DataFrame(rows)


def _threshold_events(pair: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Hypothetical threshold rebalancer.

    A w0/(1-w0) portfolio drifts with adjusted prices. When |drift| reaches
    band at a close, the hypothetical fund rebalances there (portfolio reset).
    The strategy trades when |drift| first reaches trigger_frac * band since the
    last reset: signal at that close, entry at the next close, pressure leg
    for hold_days, then an optional reversal leg for post_days. Events do not
    overlap.
    """
    sa, ba = pair["s_adj"].to_numpy(), pair["b_adj"].to_numpy()
    n = len(sa)
    w0, band = cfg["target_stock_weight"], cfg["band"]
    trig = cfg["trigger_frac"] * band
    vs, vb = w0, 1 - w0
    armed, next_free = True, 0
    reset_pos = 0
    rows = []
    for t in range(1, n):
        vs *= sa[t] / sa[t - 1]
        vb *= ba[t] / ba[t - 1]
        drift = vs / (vs + vb) - w0
        if armed and t >= next_free and abs(drift) >= trig:
            entry = t + 1
            mid = entry + cfg["hold_days"]
            exit_ = mid + cfg["post_days"]
            if exit_ < n:
                weights = _leg_weights(pair, t, cfg)
                if weights is not None:
                    r_s = sa[t] / sa[reset_pos] - 1
                    r_b = ba[t] / ba[reset_pos] - 1
                    rows.append(_event_row(pair, cfg, len(rows), t, entry, mid, exit_, drift, drift,
                                           r_s, r_b, weights))
                    next_free = exit_
                armed = False
        if abs(drift) >= band:
            total = vs + vb
            vs, vb = w0 * total, (1 - w0) * total
            armed, reset_pos = True, t
        elif not armed and abs(drift) < 0.5 * trig:
            armed = True
    return pd.DataFrame(rows)


def build_events(md: MarketData, cfg: dict, warnings=None):
    """Return (pair DataFrame, events DataFrame) for a validated config."""
    warnings = [] if warnings is None else warnings
    pair = _build_pair(md, cfg["stock"], cfg["bond"], warnings)
    if cfg["event_type"] == "month_end":
        ev = _month_end_events(pair, md, cfg, warnings)
    else:
        ev = _threshold_events(pair, cfg)
    if len(ev):
        sa, ba = pair["s_adj"].to_numpy(), pair["b_adj"].to_numpy()
        e, m, x = ev["entry_pos"].to_numpy(), ev["mid_pos"].to_numpy(), ev["exit_pos"].to_numpy()
        ws, wb = ev["w_stock"].to_numpy(), ev["w_bond"].to_numpy()
        # Risk-weighted long-stock / short-bond total return, gross of costs (for regressions).
        ev["y_pressure"] = ws * (sa[m] / sa[e] - 1) - wb * (ba[m] / ba[e] - 1)
        rev = ws * (sa[x] / sa[m] - 1) - wb * (ba[x] / ba[m] - 1)
        ev["y_reversal"] = np.where(x > m, rev, np.nan)
    return pair, ev


def _split_bounds(split: str):
    if split not in SPLITS:
        raise ConfigError(f"split must be one of {list(SPLITS)}")
    lo, hi = SPLITS[split]
    return (pd.Timestamp(lo) if lo else None), (pd.Timestamp(hi) if hi else None)


def _events_in_split(ev: pd.DataFrame, split: str) -> pd.DataFrame:
    if ev.empty:
        return ev
    lo, hi = _split_bounds(split)
    mask = pd.Series(True, index=ev.index)
    if lo is not None:
        mask &= ev["signal_date"] >= lo
    if hi is not None:
        mask &= ev["exit_date"] <= hi
    return ev[mask].reset_index(drop=True)


# ----------------------------------------------------------------------------
# Account plans and the daily accounting engine
# ----------------------------------------------------------------------------

def target_plan(ev: pd.DataFrame, account: str, post_days: int):
    """Return (actions, windows).

    actions: {position: (stock_weight, bond_weight)} target weights of NAV set
             at that close. Shares are then held constant until the next action.
    windows: list of (event_id, start_pos, end_pos) used for event returns.
    """
    actions, windows = {}, []
    if ev.empty:
        return actions, windows
    for r in ev.itertuples(index=False):
        ws, wb = r.w_stock, r.w_bond
        if account in ("A", "B", "C"):
            if not r.traded:
                continue
            d, g = r.direction, r.gross
            a_w = (-d * ws * g, d * wb * g)
            b_w = (d * ws * g, -d * wb * g)
        if account == "A":
            actions[r.entry_pos] = a_w
            actions[r.mid_pos] = (0.0, 0.0)
            windows.append((r.event_id, r.entry_pos, r.mid_pos))
        elif account == "B":
            if post_days == 0:
                continue
            actions[r.mid_pos] = b_w
            actions[r.exit_pos] = (0.0, 0.0)
            windows.append((r.event_id, r.mid_pos, r.exit_pos))
        elif account == "C":
            actions[r.entry_pos] = a_w
            if post_days > 0:
                actions[r.mid_pos] = b_w
                actions[r.exit_pos] = (0.0, 0.0)
                windows.append((r.event_id, r.entry_pos, r.exit_pos))
            else:
                actions[r.mid_pos] = (0.0, 0.0)
                windows.append((r.event_id, r.entry_pos, r.mid_pos))
        elif account == "Fixed":
            g = FROZEN["gross_exposure"]
            actions[r.entry_pos] = (-ws * g, wb * g)
            actions[r.mid_pos] = (0.0, 0.0)
            windows.append((r.event_id, r.entry_pos, r.mid_pos))
        elif account == "BondOnly":
            g = FROZEN["gross_exposure"]
            actions[r.entry_pos] = (0.0, wb * g)
            actions[r.mid_pos] = (0.0, 0.0)
            windows.append((r.event_id, r.entry_pos, r.mid_pos))
    return actions, windows


LEDGER_COLS = ["nav", "cash", "sh_stock", "sh_bond", "stock_pnl", "bond_pnl", "fin_pnl",
               "cost", "excess_pnl", "excess_ret"]


def _simulate(pair: pd.DataFrame, actions: dict, p0: int, p1: int, cost_bps: float, account: str,
              tickers=("stock", "bond")):
    """Daily share-based accounting from close p0 to close p1 (inclusive).

    Order of operations each day:
      1. price P&L on shares held since the previous close
      2. distributions: longs receive, shorts pay (ex-date convention)
      3. borrow fee on short notional at previous close, calendar days / 365
      4. interest on cash at the previous day's rf, calendar days / 360
      5. trades at today's close to reach target weights; one-way cost on traded notional
    A position opened at a close earns nothing from that day's move.
    excess_pnl = NAV change - rf * previous NAV.
    """
    sc, bc = pair["s_close"].to_numpy(float), pair["b_close"].to_numpy(float)
    sd, bd = pair["s_dist"].to_numpy(float), pair["b_dist"].to_numpy(float)
    rf, dts = pair["rf"].to_numpy(float), pair["dt_days"].to_numpy(float)
    dates = pair.index
    cap, br = FROZEN["initial_capital"], FROZEN["borrow_rate"]
    bdc, rdc = FROZEN["borrow_day_count"], FROZEN["rf_day_count"]
    crate = cost_bps / 1e4
    cash, sh_s, sh_b, nav = cap, 0.0, 0.0, cap
    out = np.zeros((p1 - p0 + 1, len(LEDGER_COLS)))
    orders = []
    for i, p in enumerate(range(p0, p1 + 1)):
        nav_prev = nav
        s_pnl = b_pnl = fin = rf_charge = 0.0
        if i > 0:
            dt = dts[p]
            ps, pb = sh_s * (sc[p] - sc[p - 1]), sh_b * (bc[p] - bc[p - 1])
            ds, db = sh_s * sd[p], sh_b * bd[p]
            brs = -br * (-sh_s) * sc[p - 1] * dt / bdc if sh_s < 0 else 0.0
            brb = -br * (-sh_b) * bc[p - 1] * dt / bdc if sh_b < 0 else 0.0
            interest = cash * rf[p - 1] * dt / rdc
            cash += ds + db + brs + brb + interest
            nav = cash + sh_s * sc[p] + sh_b * bc[p]
            rf_charge = nav_prev * rf[p - 1] * dt / rdc
            s_pnl, b_pnl, fin = ps + ds + brs, pb + db + brb, interest - rf_charge
        cost = 0.0
        if p in actions:
            ws, wb = actions[p]
            new_s, new_b = ws * nav / sc[p], wb * nav / bc[p]
            for leg, old, new, price in (("stock", sh_s, new_s, sc[p]), ("bond", sh_b, new_b, bc[p])):
                delta = new - old
                if abs(delta) < 1e-12:
                    continue
                notional = abs(delta) * price
                c = notional * crate
                cash -= delta * price + c
                cost += c
                if leg == "stock":
                    s_pnl -= c
                else:
                    b_pnl -= c
                orders.append({"date": dates[p], "account": account, "leg": leg, "shares_delta": delta,
                               "price": price, "notional": notional, "cost": c})
            sh_s, sh_b = new_s, new_b
            nav = cash + sh_s * sc[p] + sh_b * bc[p]
        excess = nav - nav_prev - rf_charge
        out[i] = (nav, cash, sh_s, sh_b, s_pnl, b_pnl, fin, cost, excess,
                  excess / nav_prev if nav_prev > 0 else 0.0)
    ledger = pd.DataFrame(out, index=dates[p0:p1 + 1], columns=LEDGER_COLS)
    ledger.index.name = "date"
    return ledger, pd.DataFrame(orders)


def _event_returns(ledger: pd.DataFrame, windows, p0: int) -> pd.DataFrame:
    if not windows:
        return pd.DataFrame(columns=["event_id", "net", "stock_leg", "bond_leg", "financing"])
    nav = ledger["nav"].to_numpy()
    ex = ledger["excess_pnl"].to_numpy()
    sp, bp, fp = (ledger[c].to_numpy() for c in ("stock_pnl", "bond_pnl", "fin_pnl"))
    rows = []
    for eid, a, b in windows:
        i0, i1 = a - p0, b - p0
        den = nav[i0 - 1]
        rows.append({"event_id": eid, "net": ex[i0:i1 + 1].sum() / den,
                     "stock_leg": sp[i0:i1 + 1].sum() / den, "bond_leg": bp[i0:i1 + 1].sum() / den,
                     "financing": fp[i0:i1 + 1].sum() / den})
    return pd.DataFrame(rows)


def backtest(pair: pd.DataFrame, ev: pd.DataFrame, cfg: dict, split: str, cost_bps=None, accounts=ACCOUNTS):
    """Run the accounting engine for each account over the split's ledger window."""
    cost_bps = FROZEN["cost_bps"] if cost_bps is None else cost_bps
    if ev.empty:
        raise ValueError("no events in split")
    lo, hi = _split_bounds(split)
    dates = pair.index
    p0 = int(ev["entry_pos"].min()) - 1
    if lo is not None:
        p0 = min(p0, max(0, int(dates.searchsorted(lo)) - 1))
    p0 = max(p0, 0)
    p1 = len(dates) - 1 if hi is None else int(dates.searchsorted(hi, side="right")) - 1
    p1 = max(p1, int(ev["exit_pos"].max()))
    out = {}
    for acct in accounts:
        actions, windows = target_plan(ev, acct, cfg["post_days"])
        ledger, orders = _simulate(pair, actions, p0, p1, cost_bps, acct)
        out[acct] = {"ledger": ledger, "orders": orders, "events": _event_returns(ledger, windows, p0)}
    return out


# ----------------------------------------------------------------------------
# Statistics
# ----------------------------------------------------------------------------

def _nw_tstat(x: np.ndarray, lags: int) -> float:
    x = np.asarray(x, float)
    n = len(x)
    if n < 3:
        return float("nan")
    u = x - x.mean()
    s = u @ u / n
    for l in range(1, min(lags, n - 1) + 1):
        s += 2 * (1 - l / (lags + 1)) * (u[l:] @ u[:-l]) / n
    if s <= 0:
        return float("nan")
    return float(x.mean() / math.sqrt(s / n))


def _hac_regression(y, x, lags: int):
    """OLS y = a + b x with Newey-West standard errors. Returns (b, t_b, n)."""
    y, x = np.asarray(y, float), np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    n = len(y)
    if n < 10 or np.std(x) == 0:
        return float("nan"), float("nan"), n
    X = np.column_stack([np.ones(n), x])
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    u = y - X @ beta
    g = X * u[:, None]
    S = g.T @ g
    for l in range(1, min(lags, n - 1) + 1):
        w = 1 - l / (lags + 1)
        gamma = g[l:].T @ g[:-l]
        S += w * (gamma + gamma.T)
    V = xtx_inv @ S @ xtx_inv
    se = math.sqrt(V[1, 1]) if V[1, 1] > 0 else float("nan")
    return float(beta[1]), float(beta[1] / se) if se else float("nan"), n


def _block_bootstrap_ci(x: np.ndarray, rng: np.random.Generator, block: int, reps: int):
    x = np.asarray(x, float)
    n = len(x)
    if n < 2 * block:
        return float("nan"), float("nan")
    n_blocks = int(math.ceil(n / block))
    means = np.empty(reps)
    for r in range(reps):
        starts = rng.integers(0, n, n_blocks)
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel() % n
        means[r] = x[idx[:n]].mean()
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def _moments(x: np.ndarray):
    x = np.asarray(x, float)
    sd = x.std(ddof=1) if len(x) > 1 else float("nan")
    if not sd or not np.isfinite(sd):
        return float("nan"), float("nan"), float("nan")
    z = (x - x.mean()) / x.std(ddof=0)
    return float(x.mean() / sd), float((z ** 3).mean()), float((z ** 4).mean())


def expected_max_sharpe(n_trials: int, sr_var: float) -> float:
    """Expected maximum Sharpe of n_trials unskilled strategies (Bailey & Lopez de Prado)."""
    if n_trials <= 1 or not (sr_var > 0):
        return 0.0
    nd, gamma = NormalDist(), 0.5772156649015329
    return math.sqrt(sr_var) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n_trials)
                                + gamma * nd.inv_cdf(1 - 1 / (n_trials * math.e)))


def probabilistic_sharpe(sr: float, sr_star: float, n_obs: int, skew: float, kurt: float) -> float:
    """P(true SR > sr_star) given an observed per-period SR (not annualized)."""
    if n_obs < 3 or not all(map(np.isfinite, (sr, sr_star, skew, kurt))):
        return float("nan")
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if denom <= 0:
        return float("nan")
    return NormalDist().cdf((sr - sr_star) * math.sqrt(n_obs - 1) / math.sqrt(denom))


def deflated_sharpe(sr, n_obs, skew, kurt, n_trials, sr_var) -> float:
    return probabilistic_sharpe(sr, expected_max_sharpe(n_trials, sr_var), n_obs, skew, kurt)


def _max_drawdown(nav: np.ndarray) -> float:
    peak = np.maximum.accumulate(nav)
    return float((nav / peak - 1).min())


def summarize_account(res: dict, ev: pd.DataFrame) -> dict:
    """Performance metrics for one account. Event returns are excess of rf, net of costs."""
    led, er = res["ledger"], res["events"]
    ann = FROZEN["annualization_days"]
    exr = led["excess_ret"].to_numpy()[1:]
    nav = led["nav"].to_numpy()
    n_days = max(len(nav) - 1, 1)
    out = {
        "n_events": int(len(er)),
        "sharpe_excess": float(exr.mean() / exr.std(ddof=1) * math.sqrt(ann)) if exr.std(ddof=1) > 0 else float("nan"),
        "ann_excess_return_pct": float(exr.mean() * ann * 100),
        "ann_vol_pct": float(exr.std(ddof=1) * math.sqrt(ann) * 100),
        "total_return_pct": float((nav[-1] / nav[0] - 1) * 100),
        "ann_total_return_pct": float(((nav[-1] / nav[0]) ** (ann / n_days) - 1) * 100),
        "max_drawdown_pct": _max_drawdown(np.cumprod(1 + led["excess_ret"].to_numpy())) * 100,
        "n_orders": int(len(res["orders"])),
        "total_cost_pct_of_capital": float(led["cost"].sum() / FROZEN["initial_capital"] * 100),
        "ledger_start": str(led.index[0].date()), "ledger_end": str(led.index[-1].date()),
    }
    if len(er) == 0:
        return out
    net = er["net"].to_numpy()
    bps = net * 1e4
    sr, sk, ku = _moments(net)
    rng = np.random.default_rng(FROZEN["random_seed"])
    lo, hi = _block_bootstrap_ci(bps, rng, FROZEN["bootstrap_block"], FROZEN["bootstrap_reps"])
    merged = er.merge(ev[["event_id", "exit_date", "quarter_end", "stock_led"]], on="event_id", how="left")
    by_year = merged.groupby(merged["exit_date"].dt.year)["net"].sum()
    top = np.sort(bps)[::-1]
    out.update({
        "mean_event_bps": float(bps.mean()),
        "median_event_bps": float(np.median(bps)),
        "std_event_bps": float(bps.std(ddof=1)) if len(bps) > 1 else float("nan"),
        "t_nw": _nw_tstat(bps, FROZEN["nw_lags"]),
        "ci95_mean_bps_low": lo, "ci95_mean_bps_high": hi,
        "hit_rate": float((bps > 0).mean()),
        "worst_event_bps": float(bps.min()), "best_event_bps": float(bps.max()),
        "mean_ex_top5_bps": float(top[5:].mean()) if len(top) > 5 else float("nan"),
        "top5_share_of_total": float(top[:5].sum() / bps.sum()) if bps.sum() != 0 else float("nan"),
        "years_positive_frac": float((by_year > 0).mean()),
        "n_years": int(len(by_year)),
        "stock_leg_mean_bps": float(er["stock_leg"].mean() * 1e4),
        "bond_leg_mean_bps": float(er["bond_leg"].mean() * 1e4),
        "financing_mean_bps": float(er["financing"].mean() * 1e4),
        "sr_event": sr, "skew_event": sk, "kurt_event": ku,
        "mean_bps_quarter_end": float(merged.loc[merged["quarter_end"] == True, "net"].mean() * 1e4),
        "mean_bps_other_months": float(merged.loc[merged["quarter_end"] == False, "net"].mean() * 1e4),
        "mean_bps_stock_led": float(merged.loc[merged["stock_led"] == True, "net"].mean() * 1e4),
        "mean_bps_bond_led": float(merged.loc[merged["stock_led"] == False, "net"].mean() * 1e4),
        "n_quarter_end": int((merged["quarter_end"] == True).sum()),
        "n_stock_led": int((merged["stock_led"] == True).sum()),
    })
    return out


def diagnostics(ev_split: pd.DataFrame, cfg: dict) -> dict:
    """Signal regressions and placebo tests on event-level gross returns.

    y_pressure: risk-weighted long-stock/short-bond return over the pressure
                window. H1 predicts slope on drift_value < 0.
    y_reversal: same over the reversal window. H3 predicts slope > 0.
    Placebos use z (account-specific gross return of a +1 position) and the
    actual signed size d*g: permutation of d*g across traded events, and d*g
    lagged by one event.
    """
    out = {}
    lags = FROZEN["nw_lags"]
    b, t, n = _hac_regression(ev_split["y_pressure"], ev_split["drift_value"], lags)
    out.update({"reg_slope_pressure": b, "reg_t_pressure": t, "reg_n": n})
    if cfg["post_days"] > 0:
        b, t, _ = _hac_regression(ev_split["y_reversal"], ev_split["drift_value"], lags)
    else:
        b, t = float("nan"), float("nan")
    out.update({"reg_slope_reversal": b, "reg_t_reversal": t})

    tr = ev_split[ev_split["traded"]].reset_index(drop=True)
    acct = cfg["primary_account"]
    if len(tr) < 10:
        out.update({"perm_pvalue": float("nan"), "gross_mean_bps": float("nan"), "lag1_placebo_bps": float("nan")})
        return out
    if acct == "A":
        z = -tr["y_pressure"].to_numpy()
    elif acct == "B":
        z = tr["y_reversal"].to_numpy()
    else:
        z = -tr["y_pressure"].to_numpy() + np.nan_to_num(tr["y_reversal"].to_numpy())
    dg = (tr["direction"] * tr["gross"]).to_numpy(float)
    obs = float((dg * z).mean())
    rng = np.random.default_rng(FROZEN["random_seed"] + 1)
    reps = FROZEN["permutation_reps"]
    perm = np.array([(rng.permutation(dg) * z).mean() for _ in range(reps)])
    out["gross_mean_bps"] = obs * 1e4
    out["perm_pvalue"] = float((np.sum(perm >= obs) + 1) / (reps + 1))
    out["lag1_placebo_bps"] = float((dg[:-1] * z[1:]).mean() * 1e4)
    return out


# ----------------------------------------------------------------------------
# Experiment log
# ----------------------------------------------------------------------------

LOG_META = ["run_id", "timestamp_utc", "status", "error", "split", "hypothesis", "config_hash",
            "engine_version", "engine_sha256", "engine_locked", "data_hash", "data_dir", "runtime_sec"]
LOG_METRICS = ["objective", "n_events", "mean_event_bps", "median_event_bps", "t_nw", "sharpe_excess",
               "max_drawdown_pct", "worst_event_bps", "hit_rate", "years_positive_frac", "mean_ex_top5_bps",
               "stock_leg_mean_bps", "bond_leg_mean_bps", "mean_bps_cost5", "mean_bps_cost10",
               "sharpe_fixed", "sharpe_bondonly", "mean_bps_fixed", "mean_bps_bondonly",
               "perm_pvalue", "gross_mean_bps", "lag1_placebo_bps",
               "reg_slope_pressure", "reg_t_pressure", "reg_slope_reversal", "reg_t_reversal",
               "sr_event", "skew_event", "kurt_event", "n_warnings"]
LOG_COLUMNS = LOG_META + [f"cfg_{k}" for k in DEFAULT_CONFIG] + LOG_METRICS


class ExperimentLog:
    """Append-only experiment record: results.csv plus one folder per run."""

    def __init__(self, root="results"):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.root / "results.csv"

    def read(self) -> pd.DataFrame:
        if not self.csv_path.exists():
            return pd.DataFrame(columns=LOG_COLUMNS)
        return pd.read_csv(self.csv_path)

    def count(self, split: str, status=("ok", "insufficient_events")) -> int:
        df = self.read()
        if df.empty:
            return 0
        return int(((df["split"] == split) & (df["status"].isin(status))).sum())

    def append(self, row: dict, csv_path=None):
        path = Path(csv_path) if csv_path else self.csv_path
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=LOG_COLUMNS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow({k: _scalar(v) for k, v in row.items()})

    def save_artifacts(self, run_id: str, artifacts: dict):
        d = self.root / "runs" / run_id
        d.mkdir(parents=True, exist_ok=True)
        for name, obj in artifacts.items():
            if isinstance(obj, pd.DataFrame):
                obj.to_csv(d / f"{name}.csv", index=not isinstance(obj.index, pd.RangeIndex))
            else:
                (d / f"{name}.json").write_text(json.dumps(_jsonable(obj), indent=2), encoding="utf-8")
        return d


def _scalar(v):
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return ""
    return v


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, pd.Timestamp):
        return str(obj.date())
    return obj


# ----------------------------------------------------------------------------
# Public entry points
# ----------------------------------------------------------------------------

def _evaluate(md: MarketData, cfg: dict, split: str, warnings: list, cost_grid=True):
    """Core evaluation shared by run_experiment, run_final_test and selftest."""
    pair, ev_all = build_events(md, cfg, warnings)
    ev = _events_in_split(ev_all, split)
    if ev.empty:
        raise ValueError(f"no events for {cfg['stock']}/{cfg['bond']} in split {split}")
    results = backtest(pair, ev, cfg, split)
    acct = cfg["primary_account"]
    summaries = {a: summarize_account(results[a], ev) for a in ACCOUNTS}
    prim = summaries[acct]
    diag = diagnostics(ev, cfg)
    cost_curve = {}
    if cost_grid:
        for c in FROZEN["cost_grid_bps"]:
            if c == FROZEN["cost_bps"]:
                s = prim
            else:
                r = backtest(pair, ev, cfg, split, cost_bps=c, accounts=[acct])
                s = summarize_account(r[acct], ev)
            cost_curve[f"{c:g}"] = {"mean_event_bps": s.get("mean_event_bps"), "sharpe_excess": s.get("sharpe_excess")}
    summary = {
        "primary_account": acct,
        "objective": prim.get("t_nw", float("nan")),
        **{k: prim.get(k) for k in ("n_events", "mean_event_bps", "median_event_bps", "t_nw", "sharpe_excess",
                                    "max_drawdown_pct", "worst_event_bps", "hit_rate", "years_positive_frac",
                                    "mean_ex_top5_bps", "stock_leg_mean_bps", "bond_leg_mean_bps",
                                    "sr_event", "skew_event", "kurt_event")},
        "mean_bps_cost5": cost_curve.get("5", {}).get("mean_event_bps"),
        "mean_bps_cost10": cost_curve.get("10", {}).get("mean_event_bps"),
        "sharpe_fixed": summaries["Fixed"].get("sharpe_excess"),
        "sharpe_bondonly": summaries["BondOnly"].get("sharpe_excess"),
        "mean_bps_fixed": summaries["Fixed"].get("mean_event_bps"),
        "mean_bps_bondonly": summaries["BondOnly"].get("mean_event_bps"),
        **{k: diag.get(k) for k in ("perm_pvalue", "gross_mean_bps", "lag1_placebo_bps", "reg_slope_pressure",
                                    "reg_t_pressure", "reg_slope_reversal", "reg_t_reversal")},
    }
    events_out = ev.drop(columns=["sig_pos", "entry_pos", "mid_pos", "exit_pos"]).copy()
    for a in ACCOUNTS:
        er = results[a]["events"]
        if len(er):
            tmp = er.set_index("event_id")
            events_out[f"{a}_net_bps"] = events_out["event_id"].map(tmp["net"] * 1e4)
            events_out[f"{a}_stock_leg_bps"] = events_out["event_id"].map(tmp["stock_leg"] * 1e4)
            events_out[f"{a}_bond_leg_bps"] = events_out["event_id"].map(tmp["bond_leg"] * 1e4)
    status = "ok" if (prim.get("n_events", 0) >= FROZEN["min_events"]) else "insufficient_events"
    return {
        "status": status,
        "summary": summary,
        "accounts": summaries,
        "diagnostics": diag,
        "cost_curve": cost_curve,
        "events": events_out,
        "ledgers": {a: results[a]["ledger"] for a in ACCOUNTS},
        "orders": pd.concat([results[a]["orders"] for a in ACCOUNTS if len(results[a]["orders"])],
                            ignore_index=True) if any(len(results[a]["orders"]) for a in ACCOUNTS) else pd.DataFrame(),
    }


def run_experiment(config: dict, split: str = "development", hypothesis: str = "",
                   data_dir="data/research", log_dir="results", save_artifacts: bool = True,
                   raise_errors: bool = False) -> dict:
    """Run one experiment and log it. This is the interface for the research loop.

    Returns a dict with keys: run_id, status, error, config (normalized),
    config_hash, split, summary, accounts, diagnostics, cost_curve, events,
    ledgers, orders, warnings, artifacts_dir.

    status: ok | insufficient_events | failed | refused.
    Every call is appended to results.csv, whatever the status.
    """
    t0 = time.time()
    log = ExperimentLog(log_dir)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    row = {"run_id": run_id, "timestamp_utc": datetime.now(timezone.utc).isoformat(), "split": split,
           "hypothesis": hypothesis, "engine_version": ENGINE_VERSION, "engine_sha256": engine_sha256()[:16],
           "data_dir": str(data_dir)}
    result = {"run_id": run_id, "split": split, "status": None, "error": None, "warnings": []}
    try:
        row["engine_locked"] = check_engine_lock(require=False)
        if not hypothesis or not str(hypothesis).strip():
            raise ConfigError("hypothesis is required: state which financial hypothesis this run tests")
        cfg = validate_config(config)
        row["config_hash"] = config_hash(cfg)
        row.update({f"cfg_{k}": v for k, v in cfg.items()})
        result.update({"config": cfg, "config_hash": row["config_hash"]})
        if split == "test":
            raise DataAccessError("split 'test' is not available to run_experiment; use run_final_test")
        if split not in SPLITS:
            raise ConfigError(f"split must be one of {list(SPLITS)}")
        if split == "validation" and log.count("validation") >= FROZEN["validation_budget"]:
            raise DataAccessError(f"validation budget of {FROZEN['validation_budget']} runs used up")
        md = load_market_data(data_dir, tickers=[cfg["stock"], cfg["bond"]], allow_beyond_research=False)
        row["data_hash"] = md.data_hash
        warnings = list(md.warnings)
        ev = _evaluate(md, cfg, split, warnings)
        result.update(ev)
        result["warnings"] = warnings
        row["status"] = ev["status"]
        row.update(ev["summary"])
        row["n_warnings"] = len(warnings)
    except (ConfigError, DataAccessError, EngineIntegrityError) as exc:
        row["status"] = "refused"
        row["error"] = f"{type(exc).__name__}: {exc}"
        result["error"] = row["error"]
        if raise_errors:
            raise
    except Exception as exc:  # noqa: BLE001  (failed runs are logged, not hidden)
        row["status"] = "failed"
        row["error"] = f"{type(exc).__name__}: {exc}"
        result["error"] = row["error"] + "\n" + traceback.format_exc(limit=3)
        if raise_errors:
            raise
    result["status"] = row["status"]
    row["runtime_sec"] = round(time.time() - t0, 3)
    log.append(row)
    if save_artifacts and result["status"] in ("ok", "insufficient_events"):
        primary = result["config"]["primary_account"]
        result["artifacts_dir"] = str(log.save_artifacts(run_id, {
            "config": {"config": result["config"], "config_hash": result["config_hash"], "hypothesis": hypothesis,
                       "split": split, "engine_version": ENGINE_VERSION, "engine_sha256": engine_sha256(),
                       "data_hash": row.get("data_hash"), "data_files": md.file_hashes, "frozen": FROZEN},
            "summary": {"summary": result["summary"], "accounts": result["accounts"],
                        "diagnostics": result["diagnostics"], "cost_curve": result["cost_curve"],
                        "warnings": result["warnings"]},
            "events": result["events"],
            f"ledger_{primary}": result["ledgers"][primary],
            "orders": result["orders"],
        }))
    return result


def run_final_test(config: dict, hypothesis: str, holdout_dir="data/holdout", log_dir="results") -> dict:
    """Evaluate one frozen candidate on the test split. Not for the research loop.

    Requires: engine.lock present and matching; the same config hash logged
    with status ok on validation. Results go to results/final_test.csv.
    """
    check_engine_lock(require=True)
    cfg = validate_config(config)
    h = config_hash(cfg)
    log = ExperimentLog(log_dir)
    df = log.read()
    if df.empty or not ((df["config_hash"] == h) & (df["split"] == "validation") & (df["status"] == "ok")).any():
        raise DataAccessError("config was not run successfully on validation; freeze a validated candidate first")
    ft_path = log.root / "final_test.csv"
    previous = pd.read_csv(ft_path) if ft_path.exists() else pd.DataFrame(columns=["config_hash"])
    prior_configs = set(previous["config_hash"].astype(str))
    md = load_market_data(holdout_dir, tickers=[cfg["stock"], cfg["bond"]], allow_beyond_research=True)
    warnings = list(md.warnings)
    res = _evaluate(md, cfg, "test", warnings)
    n_distinct = len(prior_configs | {h})
    if prior_configs - {h}:
        warnings.append(f"{n_distinct} distinct configs have now been evaluated on the test split; "
                        "report this number with the result")
    row = {"run_id": "final-" + uuid.uuid4().hex[:8], "timestamp_utc": datetime.now(timezone.utc).isoformat(),
           "status": res["status"], "split": "test", "hypothesis": hypothesis, "config_hash": h,
           "engine_version": ENGINE_VERSION, "engine_sha256": engine_sha256()[:16], "engine_locked": True,
           "data_hash": md.data_hash, "data_dir": str(holdout_dir), **{f"cfg_{k}": v for k, v in cfg.items()},
           **res["summary"], "n_warnings": len(warnings)}
    log.append(row, csv_path=ft_path)
    res.update({"run_id": row["run_id"], "config": cfg, "config_hash": h, "warnings": warnings,
                "n_distinct_configs_tested": n_distinct})
    log.save_artifacts(row["run_id"], {"config": {"config": cfg, "hypothesis": hypothesis},
                                       "summary": {"summary": res["summary"], "accounts": res["accounts"],
                                                   "diagnostics": res["diagnostics"],
                                                   "cost_curve": res["cost_curve"], "warnings": warnings},
                                       "events": res["events"]})
    return res


def selection_report(log_dir="results", split="development", top: int = 15) -> pd.DataFrame:
    """Rank logged configs with multiple-testing and robustness information.

    n_trials: distinct config hashes with status ok on this split.
    dsr: Deflated Sharpe Ratio of the per-event Sharpe, using n_trials and
         the variance of per-event Sharpe across those trials.
    nbhd_objective: mean objective over configs that differ only in timing
         keys, each by at most 2 trading days (the config itself included).
    """
    df = ExperimentLog(log_dir).read()
    if df.empty:
        return df
    df = df[(df["split"] == split) & (df["status"] == "ok")].copy()
    if df.empty:
        return df
    df = df.sort_values("timestamp_utc").drop_duplicates("config_hash", keep="last").reset_index(drop=True)
    n_trials = len(df)
    sr_var = float(np.nanvar(df["sr_event"].astype(float), ddof=1)) if n_trials > 1 else 0.0
    df["n_trials"] = n_trials
    df["dsr"] = [deflated_sharpe(r.sr_event, int(r.n_events), r.skew_event, r.kurt_event, n_trials, sr_var)
                 for r in df.itertuples()]
    cfg_cols = [f"cfg_{k}" for k in DEFAULT_CONFIG]
    timing = [f"cfg_{k}" for k in TIMING_KEYS]
    other = [c for c in cfg_cols if c not in timing]
    keys = pd.Series(["|".join(map(str, r)) for r in df[other].itertuples(index=False)], index=df.index)
    tvals = df[timing].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    nb = []
    for i in range(n_trials):
        same = (keys == keys.iloc[i]).to_numpy()
        diff = np.abs(np.nan_to_num(tvals - tvals[i], nan=0.0))
        mask = same & (diff.max(axis=1) <= 2)
        nb.append((float(df.loc[mask, "objective"].astype(float).mean()), int(mask.sum())))
    df["nbhd_objective"] = [v for v, _ in nb]
    df["nbhd_size"] = [c for _, c in nb]
    df["pass_cost5"] = df["mean_bps_cost5"].astype(float) > 0
    df["pass_beats_fixed"] = df["sharpe_excess"].astype(float) > df["sharpe_fixed"].astype(float)
    df["pass_beats_bondonly"] = df["sharpe_excess"].astype(float) > df["sharpe_bondonly"].astype(float)
    df["pass_permutation"] = df["perm_pvalue"].astype(float) < 0.05
    df["pass_not_concentrated"] = df["mean_ex_top5_bps"].astype(float) > 0
    df["n_pass"] = df[[c for c in df.columns if c.startswith("pass_")]].sum(axis=1)
    cols = ["config_hash", "hypothesis", "nbhd_objective", "nbhd_size", "objective", "dsr", "n_trials", "n_pass",
            "pass_cost5", "pass_beats_fixed", "pass_beats_bondonly", "pass_permutation", "pass_not_concentrated",
            "n_events", "mean_event_bps", "sharpe_excess", "sharpe_fixed", "sharpe_bondonly", "perm_pvalue",
            "reg_t_pressure", "reg_t_reversal"] + cfg_cols
    out = df.sort_values(["nbhd_objective", "objective"], ascending=False)[cols].reset_index(drop=True)
    out.to_csv(Path(log_dir) / f"selection_report_{split}.csv", index=False)
    return out.head(top)


def package_handoff(out_zip="handoff_autoresearch.zip", research_dir="data/research", readme="README.md") -> Path:
    """Zip what the automated-research teammate needs, and nothing from the holdout.

    Contents: backtest_engine.py, engine.lock, README.md (if present) and
    research_dir/* stored under data/research/. Refuses if the engine is not
    locked, if the lock does not match, or if research_dir has post-2019 data.
    """
    import zipfile
    check_engine_lock(require=True)
    research_dir = Path(research_dir)
    load_market_data(research_dir, allow_beyond_research=False)  # raises if holdout dates are present
    out_zip = Path(out_zip)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(ENGINE_FILE, "backtest_engine.py")
        z.write(LOCK_FILE, "engine.lock")
        readme_path = Path(readme) if Path(readme).exists() else ENGINE_FILE.with_name("README.md")
        if readme_path.exists():
            z.write(readme_path, "README.md")
        for path in sorted(research_dir.iterdir()):
            if path.is_file():
                z.write(path, f"data/research/{path.name}")
    return out_zip


def baseline_grid():
    """The first, deliberately small grid: 2 bonds x 3 entry x 3 exit = 18 configs."""
    grid = []
    for bond in ("IEF", "TLT"):
        for pre in (1, 3, 5):
            for post in (1, 3, 5):
                grid.append(({"bond": bond, "pre_days": pre, "post_days": post, "primary_account": "C"},
                             f"Baseline grid: SPY/{bond}, enter {pre}d before month-end, reverse for {post}d"))
    return grid


# ----------------------------------------------------------------------------
# Synthetic data (for selftests and for building the research loop offline)
# ----------------------------------------------------------------------------

def make_synthetic_data(out_dir, start="1986-01-01", end="2019-12-31", seed=7, tickers=None) -> Path:
    """Write random-walk data in the Yahoo CSV format. Contains no real effect."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, end)
    vols = {"stock": 0.012, "SHY": 0.0012, "IEF": 0.004, "TLT": 0.009, "VFISX": 0.0012, "VFITX": 0.004,
            "VUSTX": 0.009}
    tickers = tickers or list(INSTRUMENTS)
    common = rng.standard_normal(len(dates))
    for t in tickers:
        role = INSTRUMENTS[t]["role"]
        vol = vols["stock"] if role == "stock" else vols.get(t, 0.004)
        rho = 0.0 if role == "stock" else -0.3
        z = rho * common + math.sqrt(1 - rho ** 2) * rng.standard_normal(len(dates)) if role == "bond" else common
        r = 0.0003 + vol * z
        close = np.empty(len(dates))
        dist = np.zeros(len(dates))
        close[0] = 100.0
        pay_every = 63 if role == "stock" else 21
        yield_per = 0.005 if role == "stock" else 0.002
        for i in range(1, len(dates)):
            close[i] = close[i - 1] * (1 + r[i])
            if i % pay_every == 0:
                dist[i] = close[i - 1] * yield_per
                close[i] -= dist[i]
        tr = np.concatenate([[1.0], (close[1:] + dist[1:]) / close[:-1]])
        adj_growth = np.cumprod(tr)
        adj = adj_growth / adj_growth[-1] * close[-1]
        df = pd.DataFrame({"Date": dates, "Open": close, "High": close, "Low": close, "Close": close,
                           "Adj Close": adj, "Volume": 1_000_000, "Dividends": dist, "Stock Splits": 0.0})
        df.to_csv(out / f"{t}_daily.csv", index=False)
    pd.DataFrame({"Date": dates, "rf_annual": 0.02}).to_csv(out / "rf_daily.csv", index=False)
    pd.DataFrame({"Date": dates}).to_csv(out / "trading_calendar.csv", index=False)
    return out


# ----------------------------------------------------------------------------
# Self-tests: run after any change to this file, before re-locking
# ----------------------------------------------------------------------------

def _flat_pair(n=80, rf=0.0):
    dates = pd.bdate_range("2010-01-01", periods=n)
    pair = pd.DataFrame(index=dates)
    for tag in ("s", "b"):
        pair[f"{tag}_close"] = 100.0
        pair[f"{tag}_adj"] = 100.0
        pair[f"{tag}_dist"] = 0.0
    pair["rf"] = rf
    pair["dt_days"] = pd.Series(dates).diff().dt.days.fillna(0).to_numpy()
    return pair


def _one_event(entry, mid, exit_, ws=0.5, wb=0.5, d=1, g=1.0):
    return pd.DataFrame([{"event_id": 0, "entry_pos": entry, "mid_pos": mid, "exit_pos": exit_, "traded": True,
                          "direction": d, "gross": g, "w_stock": ws, "w_bond": wb}])


def selftest(verbose=True) -> bool:
    saved = dict(FROZEN)
    checks = []

    def check(name, cond, detail=""):
        checks.append((name, bool(cond), detail))

    try:
        FROZEN["borrow_rate"] = 0.0
        cap = FROZEN["initial_capital"]

        # 1. Timing: a jump at the entry close is not earned; a jump the day after is.
        p = _flat_pair()
        p.iloc[20:, p.columns.get_loc("s_close")] = 110.0
        actions, _ = target_plan(_one_event(20, 25, 28), "A", 3)
        led, _ = _simulate(p, actions, 10, 40, 0.0, "A")
        check("no gain from move at entry close", abs(led["nav"].iloc[-1] - cap) < 1e-6,
              f"nav={led['nav'].iloc[-1]:.2f}")
        p = _flat_pair()
        p.iloc[21:, p.columns.get_loc("s_close")] = 110.0
        led, _ = _simulate(p, actions, 10, 40, 0.0, "A")
        check("short stock loses on move after entry", abs(led["nav"].iloc[-1] - (cap - 0.5 * cap * 0.10)) < 1e-6,
              f"nav={led['nav'].iloc[-1]:.2f}")

        # 2. Dividends: price drop equal to the dividend nets to zero; short pays the dividend.
        p = _flat_pair()
        p.iloc[22:, p.columns.get_loc("s_close")] = 98.0
        p.iloc[22, p.columns.get_loc("s_dist")] = 2.0
        led, _ = _simulate(p, actions, 10, 40, 0.0, "A")
        check("dividend not double counted", abs(led["nav"].iloc[-1] - cap) < 1e-6, f"nav={led['nav'].iloc[-1]:.2f}")
        check("short pays dividend on ex-date", led["stock_pnl"].iloc[22 - 10] == 0.0 and
              abs(led["cash"].iloc[22 - 10] - led["cash"].iloc[21 - 10] + 0.5 * cap / 100 * 2.0) < 1e-6)

        # 3. Flip cost: C pays cost on entry (1x), flip (2x) and exit (1x) notional.
        p = _flat_pair()
        actions_c, _ = target_plan(_one_event(20, 25, 28), "C", 3)
        led, orders = _simulate(p, actions_c, 10, 40, 10.0, "C")
        expected = 4 * cap * 10 / 1e4
        check("flip cost on traded notional", abs(orders["cost"].sum() - expected) / expected < 1e-3,
              f"cost={orders['cost'].sum():.2f} expected~{expected:.2f}")

        # 4. Reconciliation on synthetic data with rf, borrow and dividends.
        FROZEN["borrow_rate"] = saved["borrow_rate"]
        with tempfile.TemporaryDirectory() as td:
            make_synthetic_data(td, start="2002-12-01", end="2014-12-31", tickers=["SPY", "IEF", "TLT"])
            md = load_market_data(td, tickers=["SPY", "IEF"])
            cfg = validate_config({"leg_balance": "vol_parity"})
            pair, ev = build_events(md, cfg)
            ev = _events_in_split(ev, "development")
            res = backtest(pair, ev, cfg, "development")
            for a in ACCOUNTS:
                led = res[a]["ledger"]
                comp = led["stock_pnl"] + led["bond_pnl"] + led["fin_pnl"]
                err = float((comp - led["excess_pnl"]).abs().max())
                check(f"ledger reconciles ({a})", err < 1e-6, f"max err {err:.2e}")

            # 5. Look-ahead: changing prices after the signal close must not change signal or direction.
            k = len(ev) // 2
            sig_date = ev.loc[k, "signal_date"]
            md2 = copy.deepcopy(md)
            for t in ("SPY", "IEF"):
                df = md2.panel[t]
                after = df.index > sig_date
                df.loc[after, ["close", "adj"]] *= np.linspace(0.5, 1.5, after.sum())[:, None]
            _, ev2 = build_events(md2, cfg)
            row1 = ev.loc[k]
            row2 = ev2[ev2["signal_date"] == sig_date].iloc[0]
            check("signal uses no data after signal close",
                  row1["direction"] == row2["direction"] and abs(row1["signal_value"] - row2["signal_value"]) < 1e-12
                  and abs(row1["w_stock"] - row2["w_stock"]) < 1e-12)
            check("signal strictly before entry", bool((ev["signal_date"] < ev["entry_date"]).all()))

            # 6. Threshold events: run, no overlaps, signal before entry.
            cfg_t = validate_config({"event_type": "threshold", "signal": "threshold_drift", "band": 0.03})
            _, evt = build_events(md, cfg_t)
            ok = len(evt) > 0 and bool((evt["signal_date"] < evt["entry_date"]).all()) and \
                bool((evt["entry_pos"].to_numpy()[1:] > evt["exit_pos"].to_numpy()[:-1]).all())
            check("threshold events valid and non-overlapping", ok, f"{len(evt)} events")

        # 7. Split guard.
        with tempfile.TemporaryDirectory() as td:
            make_synthetic_data(td, start="2015-01-01", end="2021-12-31", tickers=["SPY", "IEF"])
            try:
                load_market_data(td)
                check("research loader rejects post-2019 data", False)
            except DataAccessError:
                check("research loader rejects post-2019 data", True)

        # 8. Config guard.
        for bad, name in (({"pre_days": 3, "signal_offset": 3}, "signal_offset must precede entry"),
                          ({"cost_bps": 0}, "frozen key rejected"),
                          ({"stock": "SPY", "bond": "VUSTX"}, "family mismatch rejected"),
                          ({"pre_days": 30}, "range enforced")):
            try:
                validate_config(bad)
                check(name, False)
            except ConfigError:
                check(name, True)
        check("equivalent configs hash equal",
              config_hash(validate_config({})) == config_hash(validate_config({"signal_offset": 4, "band": 0.09})))
    finally:
        FROZEN.clear()
        FROZEN.update(saved)

    if verbose:
        for name, ok, detail in checks:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
    return all(ok for _, ok, _ in checks)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def _print_summary(res: dict):
    print(json.dumps(_jsonable({"run_id": res.get("run_id"), "status": res["status"], "error": res.get("error"),
                                "config_hash": res.get("config_hash"), "summary": res.get("summary"),
                                "warnings": res.get("warnings")}), indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Month-end stock-bond rebalancing backtest engine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    sub.add_parser("lock")
    p = sub.add_parser("prepare")
    p.add_argument("--raw", required=True)
    p.add_argument("--research", default="data/research")
    p.add_argument("--holdout", default="data/holdout")
    p = sub.add_parser("run")
    p.add_argument("--config", required=True, help="JSON file or JSON string")
    p.add_argument("--split", default="development", choices=["development", "validation"])
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--data", default="data/research")
    p.add_argument("--log", default="results")
    p = sub.add_parser("grid")
    p.add_argument("--data", default="data/research")
    p.add_argument("--log", default="results")
    p = sub.add_parser("report")
    p.add_argument("--log", default="results")
    p.add_argument("--split", default="development")
    p = sub.add_parser("final")
    p.add_argument("--config", required=True)
    p.add_argument("--hypothesis", required=True)
    p.add_argument("--holdout", default="data/holdout")
    p.add_argument("--log", default="results")
    p = sub.add_parser("package")
    p.add_argument("--out", default="handoff_autoresearch.zip")
    p.add_argument("--research", default="data/research")
    p = sub.add_parser("synthetic")
    p.add_argument("--out", default="synthetic_data")
    a = ap.parse_args(argv)

    def load_cfg(s):
        path = Path(s)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else json.loads(s)

    if a.cmd == "selftest":
        sys.exit(0 if selftest() else 1)
    elif a.cmd == "lock":
        if not selftest(verbose=True):
            print("selftest failed; not locking")
            sys.exit(1)
        print("locked engine sha256:", write_engine_lock())
    elif a.cmd == "prepare":
        m = prepare_split_dirs(a.raw, a.research, a.holdout)
        print(f"research files: {len(m['research'])} -> {a.research} (dates <= {RESEARCH_END})")
        print(f"holdout files:  {len(m['holdout'])} -> {a.holdout} (do not give this folder to the research agent)")
    elif a.cmd == "run":
        _print_summary(run_experiment(load_cfg(a.config), a.split, a.hypothesis, a.data, a.log))
    elif a.cmd == "grid":
        rows = []
        for cfg, hyp in baseline_grid():
            r = run_experiment(cfg, "development", hyp, a.data, a.log)
            s = r.get("summary") or {}
            rows.append({"bond": cfg["bond"], "pre": cfg["pre_days"], "post": cfg["post_days"],
                         "status": r["status"], "n": s.get("n_events"), "mean_bps": s.get("mean_event_bps"),
                         "t_nw": s.get("t_nw"), "sharpe": s.get("sharpe_excess"),
                         "sharpe_fixed": s.get("sharpe_fixed"), "perm_p": s.get("perm_pvalue"),
                         "error": r.get("error")})
        with pd.option_context("display.width", 200, "display.max_columns", 20):
            print(pd.DataFrame(rows).round(3).to_string(index=False))
    elif a.cmd == "report":
        with pd.option_context("display.width", 250, "display.max_columns", 30):
            print(selection_report(a.log, a.split).round(3).to_string(index=False))
    elif a.cmd == "final":
        res = run_final_test(load_cfg(a.config), a.hypothesis, a.holdout, a.log)
        _print_summary(res)
        print("distinct configs evaluated on test:", res["n_distinct_configs_tested"])
    elif a.cmd == "package":
        out = package_handoff(a.out, a.research)
        print(f"wrote {out}: backtest_engine.py, engine.lock, README.md, data/research/ (no holdout data)")
    elif a.cmd == "synthetic":
        print("synthetic data written to", make_synthetic_data(a.out))


if __name__ == "__main__":
    main()
