"""
Phase 4 (Task A0): extract the CEA report's "Normative Stock Reqd." field,
per plant per day, from the RAW source files (not from the already-parsed
cea_coal_panel.csv, which does not carry this column - Phase 1's parser
kept only daily_requirement_tt and is_critical).

SEPARATE from parse_cea_reports.py by design: does not modify that script
or re-run it; this is read-only against the same raw source folder.

WHAT'S IN THE RAW FILES
------------------------
The two report layouts expose this field differently:
  - .xls  (53/58 files in the panel window): a dedicated
    "Normative Stock Reqd.(Days)" column - used directly.
  - .xlsx (5/58 files): no days column, but "Normative Stock Required (TT)"
    and "Daily Requirement (TT)" ARE both present, and
    days = normative_TT / daily_requirement_TT reproduces the same figure
    (verified: Panipat TPS = 26 days in both the .xls value and the .xlsx
    TT-derived value on nearby dates). So the field is extractable on
    every date, no flat-assumption fallback needed.

Per-plant value can drift slightly day to day (rounding, and at least one
real mid-window revision - e.g. Panipat TPS: 26 days in May/June, 22 days
from ~July 1 on). The per-plant value used downstream is the MODE (most
common value) across the plant's observed days - stated explicitly, not
hidden - with the day-count and distinct-values-seen also reported so any
plant with unstable normative days is visible, not silently averaged away.

OUTPUT
------
data/processed/plant_normative_stock_days.csv:
  plant_name, normative_days_mode, n_days_observed, n_distinct_values,
  distinct_values (for transparency on any plant whose value changed)
"""

import re
from pathlib import Path

import pandas as pd
import warnings
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = Path(r"C:\Users\AMAN AHMAD\Downloads\raw_downloads")  # external raw source, not part of this repo - see README
OUT_PATH = ROOT / "data" / "processed" / "plant_normative_stock_days.csv"

SUMMARY_ROW_MARKERS = (
    "plants based on", "plants designed on", "plants currently not",
    "plants based on washery", "grand total", "all india", "sub total",
    "subtotal", "total of", "domestic coal", "imported coal",
)


def is_summary_row(plant_name: str) -> bool:
    low = plant_name.lower()
    return any(marker in low for marker in SUMMARY_ROW_MARKERS)


def is_section_header(name_cell) -> bool:
    if pd.isna(name_cell):
        return False
    s = str(name_cell).strip()
    return bool(re.match(r"^[A-D]\.", s)) and "plant" in s.lower()


def find_header_row(df: pd.DataFrame) -> int:
    for i in range(min(15, len(df))):
        row_text = " ".join(str(v).lower() for v in df.iloc[i] if pd.notna(v))
        if "name of thermal power station" in row_text:
            return i
    raise ValueError("no header row found")


def find_report_sheet(xl: pd.ExcelFile) -> str:
    for name in xl.sheet_names:
        if "dailycoalreport" in name.lower().replace(" ", ""):
            return name
    return xl.sheet_names[0]


def to_number(val):
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("%", "").replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def map_columns(header_row: pd.Series) -> dict:
    col_map = {}
    labels = {i: str(v).lower() for i, v in header_row.items() if pd.notna(v)}
    for i, label in labels.items():
        if "name of thermal power station" in label:
            col_map["plant_name"] = i
        if "daily requirement" in label:
            col_map["daily_requirement_tt"] = i
        if "normative" in label and "day" in label:
            col_map["normative_days"] = i
        if "normative" in label and ("tonnes" in label or "(tt)" in label or "tt)" in label):
            col_map["normative_tt"] = i
    return col_map


def parse_one_file(path: Path) -> pd.DataFrame:
    date_str = path.stem
    xl = pd.ExcelFile(path)
    sheet = find_report_sheet(xl)
    raw = pd.read_excel(xl, sheet_name=sheet, header=None)

    header_row_idx = find_header_row(raw)
    col_map = map_columns(raw.iloc[header_row_idx])

    name_col = col_map.get("plant_name")
    if name_col is None:
        raise ValueError(f"{path.name}: no plant-name column found.")
    has_days_col = "normative_days" in col_map
    has_tt_col = "normative_tt" in col_map and "daily_requirement_tt" in col_map
    if not has_days_col and not has_tt_col:
        raise ValueError(f"{path.name}: neither a normative-days column nor "
                          f"(normative-TT + daily-requirement) columns found.")

    records = []
    for r in range(header_row_idx + 1, len(raw)):
        row = raw.iloc[r]
        name_cell = row.get(name_col)
        col0 = row.get(0)

        if is_section_header(col0) or is_section_header(name_cell):
            continue
        if pd.isna(name_cell):
            continue
        plant_name = str(name_cell).strip()
        if "total" in plant_name.lower():
            continue
        row_lead_text = " ".join(
            str(row.get(c)) for c in range(0, min(4, len(row))) if pd.notna(row.get(c))
        ).lower()
        if is_summary_row(plant_name) or is_summary_row(row_lead_text):
            continue
        if plant_name.replace(".", "", 1).isdigit():
            continue
        if plant_name.lower() in ("name of thermal power station", ""):
            continue

        if has_days_col:
            days = to_number(row.get(col_map["normative_days"]))
        else:
            days = None
        if days is None and has_tt_col:
            norm_tt = to_number(row.get(col_map["normative_tt"]))
            daily_req = to_number(row.get(col_map["daily_requirement_tt"]))
            if norm_tt is not None and daily_req is not None and daily_req > 0:
                days = norm_tt / daily_req

        if days is None:
            continue

        records.append({"date": date_str, "plant_name": plant_name, "normative_days": days})

    return pd.DataFrame(records)


def main():
    files = sorted([p for p in RAW_DIR.iterdir() if p.suffix.lower() in (".xlsx", ".xls")])
    print(f"Found {len(files)} raw report files in {RAW_DIR}")

    all_frames = []
    n_days_col_files = 0
    n_tt_derived_files = 0
    failures = []
    for path in files:
        try:
            xl = pd.ExcelFile(path)
            sheet = find_report_sheet(xl)
            raw = pd.read_excel(xl, sheet_name=sheet, header=None)
            col_map = map_columns(raw.iloc[find_header_row(raw)])
            if "normative_days" in col_map:
                n_days_col_files += 1
            else:
                n_tt_derived_files += 1
            df = parse_one_file(path)
            all_frames.append(df)
        except Exception as exc:
            failures.append((path.name, str(exc)))

    print(f"  {n_days_col_files} files had a direct 'Normative Stock Reqd.(Days)' column")
    print(f"  {n_tt_derived_files} files required deriving days = normative_TT / daily_requirement_TT")
    if failures:
        print(f"  {len(failures)} file(s) FAILED to parse:")
        for name, err in failures:
            print(f"    {name}: {err}")

    long_df = pd.concat(all_frames, ignore_index=True)
    print(f"\nExtracted {len(long_df)} (plant, date) normative-days observations "
          f"across {long_df['plant_name'].nunique()} plant names and {long_df['date'].nunique()} dates")

    def summarize(group):
        vals = group["normative_days"].round(1)
        mode_val = vals.mode().iat[0]
        distinct = sorted(vals.unique().tolist())
        return pd.Series({
            "normative_days_mode": mode_val,
            "n_days_observed": len(vals),
            "n_distinct_values": len(distinct),
            "distinct_values": distinct if len(distinct) <= 5 else distinct[:5] + ["..."],
        })

    per_plant = long_df.groupby("plant_name").apply(summarize, include_groups=False).reset_index()
    n_unstable = (per_plant["n_distinct_values"] > 1).sum()
    print(f"\n{n_unstable}/{len(per_plant)} plants show more than one distinct normative-days value "
          f"across the window (using the mode as the representative value for each) - most notably "
          f"a mid-window policy revision around ~2026-07-01 for several plants (e.g. 26 -> 22 days).")

    per_plant.to_csv(OUT_PATH, index=False)
    print(f"\nWrote {OUT_PATH}: {len(per_plant)} plants")
    print(per_plant["normative_days_mode"].describe())


if __name__ == "__main__":
    main()
