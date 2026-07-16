"""
Phase 2 data prep: build the rail-only, cleaned CEA coal panel.

Steps (each prints row/plant counts so nothing is silently dropped):
  1. Filter to rows where mode_of_transport contains "RAIL" (keeps RAIL,
     RAIL-SEA, RAIL-SEA-RAIL, RAIL-SEA-ROAD).
  2. Standardize state-name typos ("Chhatisgarh" -> "Chhattisgarh", plus
     any other near-duplicates found by a fuzzy scan).
  3. Fix a state mis-tagging bug found during EDA: on most dates, a large
     block of rows gets stamped with a single wrong state (observed as
     "West Bengal" bleeding onto non-Bengal plants) - almost certainly a
     section-header carry-forward bug in the source report parsing, not a
     spelling typo. A plant's state cannot legitimately change day to day,
     so any date where one state's row-share spikes far above its typical
     level is treated as unreliable for that column; the plant's true
     state is recovered from the mode of its value on the *other* dates.
     Plants with no reliable date at all are marked "Unknown" rather than
     guessed.
  4. Exclude plants that are genuinely idle: ~0 total_stock_tt across ALL
     58 days AND remarks indicate non-operation. Catches both
     capitalizations of "TCP Limited" / "TCP LIMITED".

Does not touch parse_cea_reports.py or match_plant_names.py.
"""

import re
import difflib
import pathlib
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parent.parent
IN_PATH = ROOT / "data" / "raw" / "cea_coal_panel.csv"
OUT_PATH = ROOT / "data" / "processed" / "cea_coal_panel_rail_clean.csv"

STATE_TYPO_MAP = {
    "Chhatisgarh": "Chhattisgarh",
    "Uttar Pardesh": "Uttar Pradesh",
    "West Bangal": "West Bengal",
}


def scan_near_duplicates(values: pd.Series, label: str, threshold: float = 0.90):
    """Fuzzy-scan a column's unique values for near-duplicate strings
    (case/whitespace collapsed exact matches, plus high-similarity pairs)
    and print anything found, so nothing slips through silently."""
    uniques = sorted(values.dropna().unique())

    collapse = lambda s: re.sub(r"\s+", " ", s.strip().upper())
    seen = {}
    for v in uniques:
        seen.setdefault(collapse(v), []).append(v)
    exact_dupes = {k: v for k, v in seen.items() if len(v) > 1}

    print(f"[{label}] case/whitespace-collapsed near-duplicates:")
    if exact_dupes:
        for group in exact_dupes.values():
            print(f"    {group}")
    else:
        print("    none found")

    print(f"[{label}] fuzzy near-duplicates (ratio > {threshold}, excluding exact collapses):")
    reported = set()
    found_any = False
    for i, a in enumerate(uniques):
        for b in uniques[i + 1 :]:
            if collapse(a) == collapse(b):
                continue
            pair = tuple(sorted([a, b]))
            if pair in reported:
                continue
            ratio = difflib.SequenceMatcher(None, a.upper(), b.upper()).ratio()
            if ratio > threshold:
                print(f"    {ratio:.3f}  {a!r} vs {b!r}")
                reported.add(pair)
                found_any = True
    if not found_any:
        print("    none found")
    print()


def main():
    df = pd.read_csv(IN_PATH)
    n_rows_0, n_plants_0 = len(df), df["plant_name"].nunique()
    print(f"Loaded raw panel: {n_rows_0} rows, {n_plants_0} plants\n")

    # --- Step 1: rail-only filter ---
    rail_mask = df["mode_of_transport"].str.contains("RAIL", case=False, na=False)
    excluded = df[~rail_mask]
    df = df[rail_mask].copy()
    n_rows_1, n_plants_1 = len(df), df["plant_name"].nunique()
    print(
        f"Step 1 - rail-only filter: {n_rows_1}/{n_rows_0} rows kept "
        f"({n_rows_0 - n_rows_1} excluded), {n_plants_1}/{n_plants_0} plants kept "
        f"({n_plants_0 - n_plants_1} plants have zero rail-tagged rows)"
    )
    print("  Excluded volume by non-rail mode_of_transport (consumption_tt, thousand tonnes):")
    vol_by_mode = excluded.groupby("mode_of_transport")["consumption_tt"].sum().sort_values(ascending=False)
    for mode, vol in vol_by_mode.items():
        print(f"    {mode:20s} {vol:>12,.1f}")
    print()

    # --- Step 2: state near-duplicate scan + typo fix ---
    scan_near_duplicates(df["state"], "state")
    scan_near_duplicates(df["plant_name"], "plant_name")

    df["state"] = df["state"].replace(STATE_TYPO_MAP)
    print(f"Step 2 - standardized state names via: {STATE_TYPO_MAP}")
    print(f"  Unique states after fix: {sorted(df['state'].dropna().unique())}\n")

    # --- Step 3: fix state mis-tagging bug (see module docstring) ---
    # A plant's state cannot legitimately change day to day, so each date's
    # "dominant-state row share" should cluster tightly. Corrupted dates
    # form their own cluster (observed ~62-63% here) well above clean dates
    # (~9-10%) - and since the corrupted dates turned out to be the
    # *majority* of the 58 days, a median-based cutoff would pick the wrong
    # cluster as "normal". Instead, sort the per-date shares and split at
    # the single largest gap: whichever side of that gap is the minority of
    # *rows* is the corrupted side (corruption reassigns many plants to one
    # attractor state, so corrupted dates have unusually high dominant-state
    # concentration, not low).
    dominant_state = df["state"].value_counts().idxmax()
    share_by_date = df.assign(_is_dom=df["state"] == dominant_state).groupby("date")["_is_dom"].mean()
    sorted_shares = share_by_date.sort_values()
    gaps = sorted_shares.diff().iloc[1:]
    split_after = gaps.idxmax()
    split_value = sorted_shares.loc[split_after]
    bad_dates = share_by_date[share_by_date >= split_value].index

    n_multi_state_before = (df.groupby("plant_name")["state"].nunique() > 1).sum()
    print(
        f"Step 3 - state mis-tagging scan: dominant state overall is {dominant_state!r}. "
        f"Daily {dominant_state!r}-row-share splits into two clusters with the largest gap "
        f"at {gaps.max():.1%}. Flagged {len(bad_dates)}/{df['date'].nunique()} dates as "
        f"unreliable for state (share >= {split_value:.1%}): {sorted(bad_dates)}"
    )
    print(f"  Plants with an inconsistent state across the 58 days (pre-fix): {n_multi_state_before}")

    reliable = df[~df["date"].isin(bad_dates)]
    canonical_state = reliable.groupby("plant_name")["state"].agg(lambda s: s.mode().iat[0])
    unrecoverable = sorted(set(df["plant_name"]) - set(canonical_state.index))
    n_recovered_rows = df["plant_name"].isin(canonical_state.index).sum()

    df["state"] = df["plant_name"].map(canonical_state).fillna("Unknown")

    print(f"  Recovered a canonical state for {n_recovered_rows}/{len(df)} rows from reliable dates.")
    print(f"  Plants with NO reliable date (state set to 'Unknown'): {unrecoverable}")
    print(f"  Unique states after fix: {sorted(df['state'].dropna().unique())}\n")

    # --- Step 4: idle-plant exclusion ---
    plant_key = df["plant_name"].str.strip().str.upper()
    stock_by_plant = df.groupby(plant_key)["total_stock_tt"].max()
    non_op_by_plant = df.assign(_key=plant_key).groupby("_key")["remarks"].apply(
        lambda s: s.fillna("").str.contains("not in operation", case=False).all()
    )

    idle_keys = stock_by_plant[
        (stock_by_plant < 1.0) & (non_op_by_plant.reindex(stock_by_plant.index))
    ].index.tolist()
    idle_plant_names = sorted(df.loc[plant_key.isin(idle_keys), "plant_name"].unique())

    n_rows_2, n_plants_2 = len(df), df["plant_name"].nunique()
    df = df[~plant_key.isin(idle_keys)].copy()
    n_rows_3, n_plants_3 = len(df), df["plant_name"].nunique()

    print(
        f"Step 4 - idle-plant exclusion: {len(idle_keys)} plant(s) excluded "
        f"(~0 total_stock_tt on every rail day AND remarks say non-operation):"
    )
    for name in idle_plant_names:
        print(f"    - {name!r}")
    print(
        f"  Rows: {n_rows_3}/{n_rows_2} kept ({n_rows_2 - n_rows_3} dropped). "
        f"Plants: {n_plants_3}/{n_plants_2} kept ({n_plants_2 - n_plants_3} dropped)\n"
    )

    df = df.reset_index(drop=True)
    df.to_csv(OUT_PATH, index=False)

    print(f"Final rail-clean panel: {len(df)} rows, {df['plant_name'].nunique()} plants")
    print(f"Wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
