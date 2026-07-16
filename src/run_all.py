"""
Runs the REPRODUCIBLE portion of the pipeline end-to-end, in order, from
the committed data/ files. See README.md "How to reproduce" for the full
explanation of what's excluded and why - in short:

NOT run here (and why):
  - src/download_cea_coal.py       Phase 0: needs live network access to
                                    npp.gov.in. The already-downloaded raw
                                    reports are not committed to this repo
                                    (data/raw/cea_coal_panel.csv, their
                                    already-parsed output, is).
  - src/match_plant_names.py       Its output (plant_name_mapping_REVIEW.csv)
                                    was HAND-REVIEWED - 108 of 141 proposed
                                    CEA-to-WRI name matches were manually
                                    confirmed or rejected. Re-running this
                                    script would overwrite that review with
                                    unreviewed proposals. The reviewed file
                                    is committed and used as-is.
  - src/filter_nearest_mines.py    Its input (the full, unfiltered mine
                                    distance matrix) was not preserved in
                                    this repo snapshot. Only its output,
                                    data/processed/plant_mine_distances_filtered.csv,
                                    is committed, and every downstream phase
                                    reads that directly.
  - src/extract_normative_stock_days.py
  - src/extract_pct_normative.py   Both read the raw CEA .xls/.xlsx report
                                    files directly from the folder they were
                                    originally downloaded to, which is
                                    outside this repo. Their outputs
                                    (data/processed/plant_normative_stock_days.csv,
                                    plant_pct_normative.csv) are committed
                                    and used as-is.

Run from the repository root (or anywhere - every script resolves its own
paths relative to its location, not a hardcoded machine path):
    python src/run_all.py
"""

import subprocess
import sys
import time
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent

STEPS = [
    ("build_rail_clean_panel.py", "fast, a few seconds"),
    ("phase3_transportation_lp.py", "fast, ~10-30 seconds"),
    ("phase4_multiperiod_lp.py", "SLOW, ~30-60 seconds - one 720,708-variable LP solve"),
    ("phase5_scenarios.py", "VERY SLOW, ~15-20 minutes - 16 LP solves total"),
]


def main():
    print("Running the reproducible portion of the pipeline. See this file's")
    print("docstring (and README.md) for what's excluded and why.\n")

    for script_name, timing_note in STEPS:
        script_path = SRC_DIR / script_name
        print(f"=== {script_name}  [{timing_note}] ===")
        t0 = time.time()
        result = subprocess.run([sys.executable, str(script_path)])
        elapsed = time.time() - t0
        if result.returncode != 0:
            print(f"\nFAILED: {script_name} exited with code {result.returncode} after {elapsed:.0f}s")
            sys.exit(result.returncode)
        print(f"OK ({elapsed:.0f}s)\n")

    print("All steps completed. Outputs written to data/processed/.")


if __name__ == "__main__":
    main()
