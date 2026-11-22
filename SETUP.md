# Layer-1 autoresearch: setup

Files in this kit (copy them next to the contents of handoff_autoresearch.zip):

| file | who edits it | purpose |
|---|---|---|
| program.md | people only | the agent's instructions: story, branches, loop, score, rules |
| candidate.json | the agent | the one config being tested |
| notes.md | the agent | its reasoning per trial and engine requests |
| critique.md | critic session | review the proposer reads before continuing |
| run_trial.py | nobody (hash-locked) | runs the engine, computes S, KEEP/DISCARD, writes state/journal.tsv |
| overnight.py | people only | unattended driver: proposer sessions, critic passes, retries |
| setup_placebo.py | run once by a person | builds data/placebo_p10 and data/placebo_m10 from data/research |
| .claude/settings.json | people only | Claude Code permissions for this folder |

## Steps

1. Make a new empty folder on a machine (or user account) that does NOT hold data/holdout or
   month_end_data. Claude Code's Read deny rules do not stop a Python subprocess from opening
   a file, so the holdout must be physically absent.
2. Unzip handoff_autoresearch.zip into it, then copy this kit on top.
3. `python backtest_engine.py selftest`   (19 PASS lines)
4. `python setup_placebo.py`
5. `python run_trial.py --lock`           (writes harness.lock; any later edit to run_trial.py is refused)
6. Optional: `git init && git add -A && git commit -m "frozen harness"` to keep history.

## Calibration run (do this first)

7. `python overnight.py --calibrate`
   It runs the loop on placebo data until the 50-trial calibration budget is used.
8. `python run_trial.py --calibrate --status` gives S_noise (the best S reached with no
   month-end effect in the data; if no calibration trial passed the gates, use 0). Record it in program.md as the bar a candidate must clear
   before it goes to validation. Then move calib/, logs/, notes.md and critique.md to an archive
   folder and restore an empty notes.md (copy it from this kit).

## Real run, overnight

9. `python overnight.py --hours 12`   (macOS: `caffeinate -i python overnight.py --hours 12`)
   - Each block of 25 trials runs in a fresh `claude -p` session, so the context never fills.
   - After each block a critic session rewrites critique.md; the next block reads it first.
   - If a session adds no trials (for example a usage limit), it waits 30 minutes and retries;
     after 3 idle sessions in a row it stops. Transcripts are in logs/.
   - It stops when the 300-trial budget is used or the time limit is reached, then asks the
     agent for the `## Final report` section of notes.md.
10. Next morning: `python run_trial.py --status`, notes.md, critique.md, state/journal.tsv and
    `python backtest_engine.py report`. Send results/, results_placebo/ and state/ to the
    backtest owner. Validation (10 runs) and the single test run are done by people.

Before the first overnight run, do one short interactive check: run `claude` in the folder,
type `/permissions`, and confirm the allow and deny rules from .claude/settings.json are listed.
If your machine uses `python3` instead of `python`, change PY in overnight.py and the
`python` in the allow rules of .claude/settings.json.

Permissions: .claude/settings.json and overnight.py pre-approve only `python run_trial.py ...` and
edits to candidate.json, notes.md and critique.md, deny Claude's file tools on data/, and use the
dontAsk mode, so any other action is refused instead of waiting for approval overnight. A deny
rule does not stop a shell command such as `cat data/...`; that is covered by rule 3 in program.md
and by keeping the holdout off the machine.
