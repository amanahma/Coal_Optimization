"""
Phase 4 refinement: extract CEA's OWN published "% of Actual Stock vis-a-vis
Normative Stock" figure per plant per day, directly from the raw source
files. parse_cea_reports.py already locates this column as a landmark
(PCT_NORMATIVE_LABEL / _ALT / _ALT2, used for the total-stock recovery
trick) but never captures its value - this is a separate, read-only script
that does, so it does not modify parse_cea_reports.py or its outputs.

WHY THIS MATTERS
-----------------
Phase 4's stock trajectory comparison RECOMPUTES a ratio as
real_stock / safety_floor, with safety_floor built from a single
representative (mode) normative-days value per plant. But normative days
were revised mid-window (~26 -> 22 days around 2026-07-01, per Task A0).
A constant denominator against a changing real normative will disagree
with CEA's own published percentage on exactly the dates the revision
changed it. This script extracts CEA's actual number instead of
recomputing it, so that divergence can be measured directly.

UNITS - the two report layouts store this differently:
  - .xls (older): a string like '157%' - strip the % and divide by 100.
  - .xlsx (newer): a bare decimal fraction already, e.g. 1.4389 (= 143.9%)
    - verified against the .xls format for the same plant/date pattern
    (385 actual / 267.56 normative = 1.4389, matching the raw cell value).
Both are normalized to a plain ratio (1.0 = 100% of normative) here.
"""

import re
from pathlib import Path

import pandas as pd
import warnings
warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = Path(r"C:\Users\AMAN AHMAD\Downloads\raw_downloads")  # external raw source, not part of this repo - see README
OUT_PATH = ROOT / "data" / "processed" / "plant_pct_normative.csv"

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


def map_columns(header_row: pd.Series) -> dict:
    col_map = {}
    labels = {i: str(v).lower() for i, v in header_row.items() if pd.notna(v)}
    for i, label in labels.items():
        if "name of thermal power station" in label:
            col_map["plant_name"] = i
        # mojibake-tolerant: "vis-Ã -vis normative" / "vis-a-vis normative" (.xls)
        # or "as % of normative" / "% of normative" (.xlsx)
        if ("vis" in label and "normative" in label) or ("% of normative" in label) or ("as % of normative" in label):
            col_map["pct_normative"] = i
    return col_map


def parse_pct_value(raw_val):
    """Normalize both report layouts' representations to a plain ratio
    (1.0 = 100% of normative)."""
    if pd.isna(raw_val):
        return None
    if isinstance(raw_val, str):
        s = raw_val.strip().replace(",", "")
        if not s:
            return None
        try:
            return float(s.replace("%", "")) / 100.0
        except ValueError:
            return None
    if isinstance(raw_val, (int, float)):
        return float(raw_val)  # .xlsx: already a bare fraction
    return None


def parse_one_file(path: Path) -> pd.DataFrame:
    date_str = path.stem
    xl = pd.ExcelFile(path)
    sheet = find_report_sheet(xl)
    raw = pd.read_excel(xl, sheet_name=sheet, header=None)

    header_row_idx = find_header_row(raw)
    col_map = map_columns(raw.iloc[header_row_idx])

    name_col = col_map.get("plant_name")
    pct_col = col_map.get("pct_normative")
    if name_col is None:
        raise ValueError(f"{path.name}: no plant-name column found.")
    if pct_col is None:
        raise ValueError(f"{path.name}: no '% vis-a-vis normative' column found.")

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

        pct = parse_pct_value(row.get(pct_col))
        if pct is None:
            continue

        records.append({"date": date_str, "plant_name": plant_name, "cea_published_pct_normative": pct})

    return pd.DataFrame(records)


def main():
    files = sorted([p for p in RAW_DIR.iterdir() if p.suffix.lower() in (".xlsx", ".xls")])
    print(f"Found {len(files)} raw report files in {RAW_DIR}")

    all_frames = []
    failures = []
    for path in files:
        try:
            all_frames.append(parse_one_file(path))
        except Exception as exc:
            failures.append((path.name, str(exc)))

    if failures:
        print(f"{len(failures)} file(s) FAILED to parse:")
        for name, err in failures:
            print(f"    {name}: {err}")

    long_df = pd.concat(all_frames, ignore_index=True)
    long_df.to_csv(OUT_PATH, index=False)

    rail_clean = pd.read_csv(ROOT / "data" / "processed" / "cea_coal_panel_rail_clean.csv")
    rail_plants = set(rail_clean["plant_name"].unique())
    covered_plants = set(long_df["plant_name"].unique()) & rail_plants

    print(f"\nExtracted {len(long_df)} (plant, date) rows across {long_df['plant_name'].nunique()} plant names, "
          f"{long_df['date'].nunique()}/{len(files)} dates.")
    print(f"Coverage of the 138 rail-clean plants: {len(covered_plants)}/{len(rail_plants)} "
          f"({100*len(covered_plants)/len(rail_plants):.1f}%)")

    per_plant_days = long_df[long_df["plant_name"].isin(rail_plants)].groupby("plant_name")["date"].nunique()
    print(f"Rail-clean plants with all 58 dates covered: {(per_plant_days == long_df['date'].nunique()).sum()}/{len(per_plant_days)}")
    print(f"\nWrote {OUT_PATH}")


if __name__ == "__main__":
    main()
