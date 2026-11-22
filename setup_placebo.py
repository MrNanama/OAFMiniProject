"""Run ONCE by a person (not the agent), from the folder with backtest_engine.py.

Builds shifted-calendar placebo copies of data/research. Every price row is
relabelled with the date k trading days later, so the engine's "month-end"
lands k trading days before the real one (k > 0) or after it (k < 0).
Volatility clustering, fat tails and 2008 stay in the data; only the calendar
link is broken. Both folders feed the placebo penalty in the score, and
placebo_p10 also serves as the fake "real" data for the calibration run.

    python setup_placebo.py
"""
from pathlib import Path
import pandas as pd

SRC = Path("data/research")
SHIFTS = {"placebo_p10": 10, "placebo_m10": -10}


def make(dst: Path, k: int):
    dst.mkdir(parents=True, exist_ok=True)
    cal_col = pd.read_csv(SRC / "trading_calendar.csv").columns[0]
    all_dates = set()
    for f in SRC.glob("*_daily.csv"):
        df = pd.read_csv(f)
        d = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d").reset_index(drop=True)
        if k > 0:
            df = df.iloc[:-k].copy(); df["Date"] = d.iloc[k:].to_numpy()
        else:
            df = df.iloc[-k:].copy(); df["Date"] = d.iloc[:k].to_numpy()
        df.to_csv(dst / f.name, index=False)
        if f.name != "rf_daily.csv":
            all_dates |= set(df["Date"])
    pd.DataFrame({cal_col: sorted(all_dates)}).to_csv(dst / "trading_calendar.csv", index=False)


if __name__ == "__main__":
    for name, k in SHIFTS.items():
        make(Path("data") / name, k)
        print(f"data/{name}: shift {k:+d} trading days")
