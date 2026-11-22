"""
overnight.py - run the Layer-1 loop unattended until the trial budget is used.

It starts a fresh non-interactive Claude Code session (`claude -p`) for every block of
trials, so the context never fills up, then a critic session that rewrites critique.md,
and repeats. All research state lives in files (state/, notes.md, critique.md), so each
new session picks up where the last one stopped.

    python overnight.py                 real run (budget 300)
    python overnight.py --calibrate     noise calibration (budget 50)
    python overnight.py --hours 10      stop after 10 hours of wall-clock time

Keep the computer awake (macOS: `caffeinate -i python overnight.py`; Windows: set sleep to
"Never" while it runs). Session transcripts go to logs/.
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = "python"                 # the command the agent uses; must match the allow rules below
TRIALS_PER_SESSION = 25       # one proposer session = up to this many trials, then a critic pass
MAX_TURNS_PROPOSER = 160      # about 4-6 agent turns per trial
MAX_TURNS_CRITIC = 20
WAIT_AFTER_FAILURE_MIN = 30   # e.g. a usage limit: wait, then retry
MAX_IDLE_SESSIONS = 3         # stop if this many sessions in a row add no trials
BUDGET = {"real": 300, "calibrate": 50}

PROPOSER_TOOLS = [
    f"Bash({PY} run_trial.py)", f"Bash({PY} run_trial.py *)",
    "Read", "Edit(./candidate.json)", "Write(./candidate.json)", "Edit(./notes.md)", "Write(./notes.md)",
]
CRITIC_TOOLS = ["Read", "Edit(./critique.md)", "Write(./critique.md)"]
DENY = ["Read(./data/**)", "Edit(./run_trial.py)", "Edit(./backtest_engine.py)", "Edit(./program.md)",
        "Bash(curl *)", "Bash(wget *)", "Bash(rm *)", f"Bash({PY} -c *)"]


def trials_used(mode: str) -> int:
    f = HERE / ("calib/state" if mode == "calibrate" else "state") / "journal.tsv"
    if not f.exists():
        return 0
    with open(f, newline="", encoding="utf-8") as fh:
        return sum(1 for _ in csv.DictReader(fh, delimiter="\t"))


def run_claude(prompt: str, tools: list[str], max_turns: int, log_name: str) -> int:
    cmd = ["claude", "-p", prompt, "--permission-mode", "dontAsk", "--max-turns", str(max_turns),
           "--output-format", "text", "--allowedTools", *tools, "--disallowedTools", *DENY]
    (HERE / "logs").mkdir(exist_ok=True)
    log = HERE / "logs" / f"{datetime.now():%Y%m%d_%H%M%S}_{log_name}.txt"
    with open(log, "w", encoding="utf-8") as fh:
        fh.write("$ " + " ".join(cmd[:2]) + " <prompt> " + " ".join(cmd[3:]) + "\n\n")
        fh.flush()
        proc = subprocess.run(cmd, cwd=HERE, stdout=fh, stderr=subprocess.STDOUT, text=True)
    return proc.returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--hours", type=float, default=12.0)
    args = ap.parse_args()
    mode = "calibrate" if args.calibrate else "real"
    flag = " --calibrate" if args.calibrate else ""
    run_cmd = f"`{PY} run_trial.py{flag}`"
    deadline = time.time() + args.hours * 3600

    proposer = (
        f"Read program.md, then notes.md and critique.md if they exist, then run `{PY} run_trial.py{flag} --status`. "
        f"{'This is a CALIBRATION run: wherever program.md says `python run_trial.py`, use ' + run_cmd + '. ' if args.calibrate else ''}"
        f"Then follow the loop in program.md for at most {TRIALS_PER_SESSION} counted trials in this session. "
        f"After each trial append your notes to notes.md. Work without asking questions; nobody is watching. "
        f"If the harness says BUDGET EXHAUSTED, write the final section of notes.md described in program.md and stop. "
        f"Otherwise stop after {TRIALS_PER_SESSION} counted trials."
    )
    critic = (
        "You are the critic. Read program.md, the journal file "
        f"({'calib/state' if args.calibrate else 'state'}/journal.tsv) and notes.md. "
        "Do not run anything and do not edit any file except critique.md. Overwrite critique.md with: "
        "(1) which KEEP decisions rest on one fold or on a few events; (2) which branches are under-explored or "
        "were abandoned too early; (3) which recent hypotheses look like parameter fishing rather than an economic "
        "idea; (4) three specific trials worth running next, each with its economic reason."
    )

    idle = 0
    session = 0
    print(f"[{datetime.now():%H:%M}] start {mode}: {trials_used(mode)}/{BUDGET[mode]} trials used")
    while trials_used(mode) < BUDGET[mode] and time.time() < deadline:
        session += 1
        before = trials_used(mode)
        rc = run_claude(proposer, PROPOSER_TOOLS, MAX_TURNS_PROPOSER, f"{mode}_proposer_{session:02d}")
        after = trials_used(mode)
        print(f"[{datetime.now():%H:%M}] session {session}: exit {rc}, trials {before} -> {after}/{BUDGET[mode]}")
        if after == before:
            idle += 1
            if idle >= MAX_IDLE_SESSIONS:
                print("stopping: no new trials in the last sessions; read the latest file in logs/")
                break
            print(f"no new trials; waiting {WAIT_AFTER_FAILURE_MIN} min before retrying")
            time.sleep(WAIT_AFTER_FAILURE_MIN * 60)
            continue
        idle = 0
        if after < BUDGET[mode]:
            rc = run_claude(critic, CRITIC_TOOLS, MAX_TURNS_CRITIC, f"{mode}_critic_{session:02d}")
            print(f"[{datetime.now():%H:%M}] critic pass: exit {rc}")

    if trials_used(mode) >= BUDGET[mode] and "## Final" not in (HERE / "notes.md").read_text(encoding="utf-8"):
        run_claude(proposer, PROPOSER_TOOLS, 40, f"{mode}_final_report")
    print(f"[{datetime.now():%H:%M}] done: {trials_used(mode)}/{BUDGET[mode]} trials. "
          f"Next: `{PY} run_trial.py{flag} --status` and notes.md")


if __name__ == "__main__":
    sys.exit(main())
