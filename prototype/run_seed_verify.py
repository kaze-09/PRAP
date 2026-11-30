"""Fresh-seed verification of the reported PRAP cells.

Writes only under ``seed_verify_20261130/`` (or ``--out``). Does not touch
``unified_seed_rerun/``, ``combo_gate_orch/``, ``design_doc_rerun/``,
``constraint_runs/``, or ``natural_error_runs/``.

The eight-agent injection seed is ``verify-20261130-8-0.3-{trial}`` (the arm
name is not included, so the five arms and the later combination arm share
one new injection set). Topology T2/C4 injection stays deterministic.
Design-file, plan-slip, constraint, and natural-read faults stay the
deterministic faults from the posted runners; the new prefix only labels the
trial. LLM calls are still temperature 0.2 with no API seed, matching the
posted runners, so a second run of the same prefix is not token-identical.

  python run_seed_verify.py --phase offline
  python run_seed_verify.py --phase inject
  python run_seed_verify.py --phase live
  python run_seed_verify.py --phase compare
  python run_seed_verify.py --phase all
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
TAG = "verify-20261130"
DEFAULT_OUT = os.path.join(HERE, "seed_verify_20261130")
OFFICIAL_DIRS = {
    "unified_seed_rerun",
    "combo_gate_orch",
    "design_doc_rerun",
    "constraint_runs",
    "natural_error_runs",
}
SHANGHAI = timezone(timedelta(hours=8))


def log(out: str, msg: str) -> None:
    os.makedirs(out, exist_ok=True)
    line = f"{datetime.now(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S %z')} {msg}"
    print(line, flush=True)
    with open(os.path.join(out, "campaign.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def refuse_official(path: str) -> None:
    leaf = os.path.basename(os.path.abspath(path).rstrip(os.sep))
    if leaf in OFFICIAL_DIRS:
        raise SystemExit(f"refusing to write into official log dir {path}")


def run_cmd(out: str, name: str, argv: list[str], log_path: str) -> int:
    log(out, f"BEGIN {name}: {' '.join(argv)}")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    env = os.environ.copy()
    # Posted trial logs use naive local time from the machine that ran them
    # (Asia/Shanghai). This VM's clock is UTC, so child processes need the zone.
    env["TZ"] = "Asia/Shanghai"
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(f"\n===== {name} =====\n")
        fh.flush()
        proc = subprocess.run(
            argv, cwd=HERE, stdout=fh, stderr=subprocess.STDOUT, check=False,
            env=env,
        )
    log(out, f"END {name}: exit {proc.returncode}")
    return proc.returncode


def offline(out: str) -> int:
    folder = os.path.join(out, "offline")
    os.makedirs(folder, exist_ok=True)
    steps = [
        ("e1", [PY, "run_e1.py"]),
        ("design-selftest", [PY, "run_design_doc.py", "--suite", "selftest"]),
        ("constraint-selftest", [PY, "run_constraint.py", "--suite", "selftest"]),
        ("natural-selftest", [PY, "run_natural_error.py", "--selftest"]),
    ]
    rc = 0
    for name, argv in steps:
        code = run_cmd(out, name, argv, os.path.join(folder, f"{name}.log"))
        rc = rc or code
    code = run_cmd(
        out, "fuzz-new-seeds",
        [PY, "-c", FUZZ_SCRIPT],
        os.path.join(folder, "fuzz_seeds_10000_10399.log"),
    )
    return rc or code


FUZZ_SCRIPT = r"""
import sys
from fuzz_invariants import fuzz_seed
start, n, events = 10000, 400, 300
for label, max_hold in (("none", None), ("50", 50)):
    bad = []
    for seed in range(start, start + n):
        bad.extend(fuzz_seed(seed, events, max_hold))
    print(f"seeds {start}..{start + n - 1} x {events} max_hold={label}: "
          f"{len(bad)} violations")
    for v in bad[:20]:
        print("  [VIOLATION]", v)
    if bad:
        sys.exit(1)
print("new-seed fuzzer passed I1-I7")
"""


def live_steps(out: str) -> list[tuple[str, list[str]]]:
    grid = os.path.join(out, "grid")
    combo = os.path.join(out, "combo")
    design = os.path.join(out, "design")
    constraint = os.path.join(out, "constraint")
    natural = os.path.join(out, "natural")
    grid_prefix = TAG
    return [
        ("grid-all", [
            PY, "run_unified_confirmatory.py", "--suite", "all", "--trials", "30",
            "--out-dir", grid, "--seed-prefix", grid_prefix,
        ]),
        ("combo-all", [
            PY, "run_combo_gate_orch.py", "--suite", "all", "--trials", "30",
            "--out-dir", combo, "--seed-prefix", grid_prefix,
        ]),
        ("design-obs", [
            PY, "run_design_doc.py", "--suite", "all", "--trials", "100",
            "--out-dir", design, "--seed-prefix", f"{TAG}-design",
        ]),
        ("design-recovery", [
            PY, "run_design_doc.py", "--suite", "recovery", "--trials", "100",
            "--out-dir", design, "--seed-prefix", f"{TAG}-design",
        ]),
        ("design-planslip", [
            PY, "run_design_doc.py", "--suite", "planslip", "--trials", "10",
            "--out-dir", design, "--seed-prefix", f"{TAG}-design",
        ]),
        ("constraint-all", [
            PY, "run_constraint.py", "--suite", "all", "--trials", "10",
            "--out-dir", constraint, "--seed-prefix", f"{TAG}-constraint",
        ]),
        ("natural-both", [
            PY, "run_natural_error.py", "--stage", "both", "--trials", "30",
            "--out-dir", natural, "--seed-prefix", f"{TAG}-natural",
        ]),
    ]


def live(out: str, only: str) -> int:
    for name, argv in live_steps(out):
        if only and only != name:
            continue
        code = run_cmd(out, name, argv, os.path.join(out, "live.log"))
        if code != 0:
            return code
    return 0


def write_protocol(out: str) -> None:
    path = os.path.join(out, "PROTOCOL.txt")
    if os.path.exists(path):
        return
    text = f"""Fresh-seed verification campaign
Frozen before the live API calls: {datetime.now(SHANGHAI).strftime('%Y-%m-%d %H:%M:%S %z')}

This folder is a new sample. It does not replace the posted logs.

Eight-agent and combination arm share seed prefix {TAG!r}:
  {TAG}-8-0.3-{{trial}}
The arm name is not in the seed. This redraws the +1 x injection
(expected rate 0.30, expected effective rate 0.225). Model assignment
stays (agent_index + trial) % 2.

T2/C4 injection is still always agent B, +1 x. Design-file observation
bias is still a persistent +1 mm on B's observed bore. Plan-slip is still
+1 mm on B's submitted wall and outer with a correct cache. Constraint
conditions P and O are unchanged. Natural-read still injects nothing.
Those cells use seed prefixes {TAG}-design, {TAG}-design-planslip,
{TAG}-constraint, and {TAG}-natural. The new string does not redraw a
random fault; the new sample is the temperature-0.2 model draw. The API
request still sends no seed, as in the posted runners.

Sample sizes match the posted cells: eight-agent and T2/C4 and combination
n=30; design-file observation and recovery n=100; plan-slip n=10;
constraint n=10 per condition; natural-read stage A 100 extracts and
stage B n=30.

Decision rules for "does the conclusion change" are in
summarize_seed_verify.py and were written with this protocol, before the
live trials in this folder. A HOLDS / CHANGED line is that rule, not a
new confirmatory test.
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("offline", "inject", "live", "compare", "all"),
                    default="all")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--only", default="",
                    help="live step name to run (grid-all, combo-all, design-obs, ...)")
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    refuse_official(out)
    os.makedirs(out, exist_ok=True)
    write_protocol(out)
    rc = 0
    if args.phase in ("offline", "all"):
        rc = offline(out) or rc
    if args.phase in ("inject", "all", "live"):
        if args.phase != "live" or args.only in ("", "grid-all"):
            # inject is the first part of grid-all; a standalone inject is for inspection
            if args.phase == "inject":
                grid = os.path.join(out, "grid")
                code = run_cmd(out, "grid-inject", [
                    PY, "run_unified_confirmatory.py", "--suite", "inject",
                    "--trials", "30", "--out-dir", grid, "--seed-prefix", TAG,
                ], os.path.join(out, "live.log"))
                rc = code or rc
    if args.phase in ("live", "all"):
        code = live(out, args.only)
        rc = code or rc
    if args.phase in ("compare", "all") or (args.phase == "live" and not args.only):
        code = run_cmd(out, "compare", [
            PY, "summarize_seed_verify.py", "--root", out,
        ], os.path.join(out, "compare.log"))
        rc = code or rc
    log(out, f"phase {args.phase} finished rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
