"""
Parses CEA Daily Coal Stock Report files (both .xlsx and .xls formats)
into a single clean long-format panel: one row per plant per day.

WHY THIS IS NON-TRIVIAL
------------------------
The report comes in two different layouts depending on the date:
  - .xlsx (recent): State is its own column; data starts ~row 11
  - .xls  (older):  merged cells create empty columns; State appears
                    as section-header ROWS, not a column; different
                    column positions entirely
This parser detects the header row by TEXT (not a hardcoded row number)
and maps columns by matching header labels, so it survives both formats
and minor drift.

TRICKY BIT — TOTAL STOCK
-------------------------
"Actual Stock" is split into Indigenous / Import / Total across several
columns, and the header only labels the first. We recover TOTAL stock as
the rightmost numeric value between the "Actual Stock" header column and
the "% vis-a-vis Normative" column. Verified correct on both formats.

INPUT
-----
A folder of downloaded report files named YYYY-MM-DD.xlsx / .xls
(i.e. the output of download_cea_coal.py)

OUTPUT
------
cea_coal_panel.csv with columns:
  date, state, genco, mode_of_transport, plant_name, capacity_mw,
  daily_requirement_tt, total_stock_tt, receipt_tt, consumption_tt,
  is_critical, remarks, section, source_file

  (TT = thousand tonnes, the report's native unit for both formats)

HOW TO RUN
----------
    python parse_cea_reports.py --input-dir raw_downloads --out cea_coal_panel.csv

Requires: pip install pandas openpyxl xlrd
"""

import argparse
import re
from pathlib import Path

import pandas as pd
import warnings
warnings.filterwarnings("ignore")


# Header-label -> internal field. Matched as case-insensitive substrings
# against the detected header row. Order matters only for readability.
HEADER_PATTERNS = {
    "mode_of_transport": "mode of transport",
    "plant_name": "name of thermal power station",
    "capacity_mw": "capacity (mw)",
    "daily_requirement_tt": "daily requirement",
    "critical": "critical",
    "receipt_tt": "receipt of the day",
    "consumption_tt": "consumption of the day",
    "remarks": "remarks",
}
# Located separately because of the split-column problem described above.
ACTUAL_STOCK_LABEL = "actual stock"
PCT_NORMATIVE_LABEL = "vis-à-vis normative"      # xls
PCT_NORMATIVE_LABEL_ALT = "% of normative"        # xlsx variant
PCT_NORMATIVE_LABEL_ALT2 = "as % of normative"    # xlsx variant

INDIAN_STATES = {
    "andhra pradesh", "assam", "bihar", "chhattisgarh", "gujarat", "haryana",
    "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra",
    "meghalaya", "odisha", "orissa", "punjab", "rajasthan", "tamil nadu",
    "telangana", "uttar pradesh", "uttarakhand", "west bengal", "delhi",
    "chandigarh", "puducherry", "jammu and kashmir", "himachal pradesh",
    "goa",
}

# Aggregate/summary rows that appear at the bottom of the report — these are
# national category totals, NOT individual plants, and must be dropped.
SUMMARY_ROW_MARKERS = (
    "plants based on", "plants designed on", "plants currently not",
    "plants based on washery", "grand total", "all india", "sub total",
    "subtotal", "total of", "domestic coal", "imported coal",
)


def normalize_mode(raw):
    """Clean up mode-of-transport strings: uppercase, fix known typo,
    standardize separators. Returns None if the value isn't a real mode."""
    if raw is None or pd.isna(raw):
        return None
    s = str(raw).strip().upper()
    if not s or s.replace(".", "").replace("-", "").isdigit():
        return None  # numeric garbage that slipped through
    s = s.replace("RAIIL", "RAIL")       # source typo
    s = re.sub(r"\s*-\s*", "-", s)        # normalize "RAIL - SEA" -> "RAIL-SEA"
    return s


def is_summary_row(plant_name: str) -> bool:
    low = plant_name.lower()
    return any(marker in low for marker in SUMMARY_ROW_MARKERS)


def find_report_sheet(xl: pd.ExcelFile) -> str:
    for name in xl.sheet_names:
        if "dailycoalreport" in name.lower().replace(" ", ""):
            return name
    return xl.sheet_names[0]  # fall back to first sheet


def find_header_row(df: pd.DataFrame) -> int:
    """Row index whose cells contain 'Name of Thermal Power Station'."""
    for i in range(min(15, len(df))):
        row_text = " ".join(str(v).lower() for v in df.iloc[i] if pd.notna(v))
        if "name of thermal power station" in row_text:
            return i
    raise ValueError("Could not locate header row (no 'Name of Thermal Power Station').")


def map_columns(header_row: pd.Series) -> dict:
    """Build {field: column_index} by substring-matching header labels."""
    col_map = {}
    labels = {i: str(v).lower() for i, v in header_row.items() if pd.notna(v)}
    for field, pattern in HEADER_PATTERNS.items():
        for i, label in labels.items():
            if pattern in label:
                col_map[field] = i
                break
    # stock + pct-normative columns for the total-stock recovery trick
    for i, label in labels.items():
        if ACTUAL_STOCK_LABEL in label:
            col_map["_actual_stock_col"] = i
            break
    for i, label in labels.items():
        if (PCT_NORMATIVE_LABEL in label or PCT_NORMATIVE_LABEL_ALT in label
                or PCT_NORMATIVE_LABEL_ALT2 in label):
            col_map["_pct_normative_col"] = i
            break
    return col_map


def recover_total_stock(row: pd.Series, stock_col: int, pct_col: int):
    """Rightmost numeric value strictly between stock_col and pct_col."""
    if stock_col is None or pct_col is None:
        return None
    for c in range(pct_col - 1, stock_col - 1, -1):
        val = row.get(c)
        if pd.notna(val) and isinstance(val, (int, float)):
            return float(val)
    return None


def to_number(val):
    """Parse '78%', '1.7', 74, etc. into a float; None if not numeric."""
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace("%", "").replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def is_section_header(name_cell) -> bool:
    if pd.isna(name_cell):
        return False
    s = str(name_cell).strip()
    return bool(re.match(r"^[A-D]\.", s)) and "plant" in s.lower()


def parse_one_file(path: Path) -> pd.DataFrame:
    date_str = path.stem  # filename is YYYY-MM-DD
    xl = pd.ExcelFile(path)
    sheet = find_report_sheet(xl)
    raw = pd.read_excel(xl, sheet_name=sheet, header=None)

    header_row_idx = find_header_row(raw)
    col_map = map_columns(raw.iloc[header_row_idx])

    name_col = col_map.get("plant_name")
    if name_col is None:
        raise ValueError(f"{path.name}: no plant-name column found.")

    # Does this format have a dedicated State column? (xlsx yes, xls no)
    state_col = None
    for i, v in raw.iloc[header_row_idx].items():
        if pd.notna(v) and str(v).strip().lower() == "state":
            state_col = i
            break
    genco_col = None
    for i, v in raw.iloc[header_row_idx].items():
        if pd.notna(v) and str(v).strip().lower() == "genco":
            genco_col = i
            break

    records = []
    current_state = None
    current_section = None

    for r in range(header_row_idx + 1, len(raw)):
        row = raw.iloc[r]
        name_cell = row.get(name_col)
        col0 = row.get(0)

        # section markers (A./B./C./D. ... PLANT ...)
        if is_section_header(col0) or is_section_header(name_cell):
            current_section = str(col0 if is_section_header(col0) else name_cell).strip()[:60]
            continue

        # In xls, State is a section-header row: text in col 0, no plant name
        if pd.isna(name_cell):
            if pd.notna(col0):
                candidate = str(col0).strip().lower()
                if candidate in INDIAN_STATES:
                    current_state = str(col0).strip()
            continue

        plant_name = str(name_cell).strip()
        # skip subtotal / total rows
        if "total" in plant_name.lower():
            continue
        # skip national summary/aggregate rows (not individual plants).
        # In xlsx these rows put the marker text in an EARLIER column than
        # plant_name (e.g. col 1 = "Plants based on domestic coal"), so
        # check the whole row's leading cells, not just the name column.
        row_lead_text = " ".join(
            str(row.get(c)) for c in range(0, min(4, len(row))) if pd.notna(row.get(c))
        ).lower()
        if is_summary_row(plant_name) or is_summary_row(row_lead_text):
            continue
        # skip the column-number legend row (plant_name is a bare integer)
        if plant_name.replace(".", "", 1).isdigit():
            continue
        # skip stray header-ish rows
        if plant_name.lower() in ("name of thermal power station", ""):
            continue

        # State: prefer dedicated column (xlsx), else carried-down (xls)
        if state_col is not None and pd.notna(row.get(state_col)):
            state_val = str(row.get(state_col)).strip()
        else:
            state_val = current_state

        total_stock = recover_total_stock(
            row, col_map.get("_actual_stock_col"), col_map.get("_pct_normative_col")
        )
        critical_raw = row.get(col_map["critical"]) if "critical" in col_map else None
        mode_val = normalize_mode(row.get(col_map.get("mode_of_transport")))

        # A row with no usable numeric data is almost certainly a stray
        # header/section artifact — drop it.
        if total_stock is None and to_number(row.get(col_map.get("capacity_mw"))) is None:
            continue

        records.append({
            "date": date_str,
            "state": state_val,
            "genco": str(row.get(genco_col)).strip() if genco_col is not None and pd.notna(row.get(genco_col)) else None,
            "mode_of_transport": mode_val,
            "plant_name": plant_name,
            "capacity_mw": to_number(row.get(col_map.get("capacity_mw"))),
            "daily_requirement_tt": to_number(row.get(col_map.get("daily_requirement_tt"))),
            "total_stock_tt": total_stock,
            "receipt_tt": to_number(row.get(col_map.get("receipt_tt"))),
            "consumption_tt": to_number(row.get(col_map.get("consumption_tt"))),
            "is_critical": pd.notna(critical_raw) and str(critical_raw).strip() not in ("", "0", "0.0"),
            "remarks": str(row.get(col_map.get("remarks"))).strip() if col_map.get("remarks") is not None and pd.notna(row.get(col_map.get("remarks"))) else None,
            "section": current_section,
            "source_file": path.name,
        })

    return pd.DataFrame(records)


def main():
    parser = argparse.ArgumentParser(description="Parse CEA daily coal reports into a panel")
    parser.add_argument("--input-dir", required=True, help="folder of YYYY-MM-DD.xlsx/.xls files")
    parser.add_argument("--out", default="cea_coal_panel.csv")
    args = parser.parse_args()

    in_dir = Path(args.input_dir)
    files = sorted([p for p in in_dir.iterdir()
                    if p.suffix.lower() in (".xlsx", ".xls")])
    if not files:
        print(f"No .xlsx/.xls files found in {in_dir}")
        return

    all_frames = []
    per_file_report = []
    for path in files:
        try:
            df = parse_one_file(path)
            all_frames.append(df)
            per_file_report.append((path.name, len(df), "ok"))
        except Exception as exc:
            per_file_report.append((path.name, 0, f"FAILED: {exc}"))

    print("=== PER-FILE PARSE REPORT ===")
    for name, n, status in per_file_report:
        print(f"  {name}: {n} plant-rows [{status}]")

    if not all_frames:
        print("\nNothing parsed successfully.")
        return

    panel = pd.concat(all_frames, ignore_index=True)
    panel.to_csv(args.out, index=False)

    print(f"\n=== COMBINED PANEL ===")
    print(f"Total rows: {len(panel)}")
    print(f"Unique plants: {panel['plant_name'].nunique()}")
    print(f"Dates covered: {panel['date'].nunique()}")
    print(f"Mode of transport breakdown:")
    print(panel["mode_of_transport"].value_counts(dropna=False).to_string())
    print(f"\nSaved to {args.out}")


if __name__ == "__main__":
    main()
