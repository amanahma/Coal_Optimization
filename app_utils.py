"""
Shared data loaders and caveat components for the Streamlit app.

READ-ONLY: every function here reads an already-computed output file from
data/. Nothing in this module (or anywhere in the app) solves an LP or
re-derives a result - see README.md and docs/formulation.md for how each
number was actually produced.
"""

import json
import pathlib

import pandas as pd
import streamlit as st

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data"

TARIFF_DEFAULT = 1.5  # Rs/tonne-km, the placeholder used throughout Phases 2-5
MATCHED_THRESHOLD_SHIPPED = 0.25
YOUDEN_THRESHOLD = 0.245


# --------------------------------------------------------------------------
# CSV / Excel loaders
# --------------------------------------------------------------------------

@st.cache_data
def load_rail_clean_panel() -> pd.DataFrame:
    return pd.read_csv(DATA / "processed" / "cea_coal_panel_rail_clean.csv")


@st.cache_data
def load_trajectories() -> pd.DataFrame:
    return pd.read_csv(DATA / "processed" / "multiperiod_stock_trajectories.csv")


@st.cache_data
def load_lp_solution() -> pd.DataFrame:
    return pd.read_csv(DATA / "processed" / "lp_solution.csv")


@st.cache_data
def load_scenario_results() -> pd.DataFrame:
    return pd.read_csv(DATA / "processed" / "scenario_results.csv")


@st.cache_data
def load_plant_name_mapping() -> pd.DataFrame:
    return pd.read_csv(DATA / "processed" / "plant_name_mapping_REVIEW.csv")


@st.cache_data
def load_plant_nodes() -> pd.DataFrame:
    return pd.read_csv(DATA / "external" / "india_coal_plants_nodes.csv")


@st.cache_data
def load_mines() -> pd.DataFrame:
    mines = pd.read_excel(
        DATA / "external" / "Indian_Coal_Mines_Dataset_January_2021-1.xlsx",
        sheet_name="Mines Datasheet",
    )
    mines.columns = [c.strip() for c in mines.columns]
    return mines


# --------------------------------------------------------------------------
# JSON loaders
# --------------------------------------------------------------------------

@st.cache_data
def _load_json(relpath: str) -> dict:
    with open(DATA / relpath) as f:
        return json.load(f)


@st.cache_data
def load_scenario_summary() -> dict:
    return _load_json("processed/scenario_summary.json")


@st.cache_data
def load_phase4_metrics() -> dict:
    return _load_json("processed/phase4_metrics.json")


@st.cache_data
def load_lp_vs_baseline() -> dict:
    return _load_json("processed/lp_vs_baseline_comparison.json")


@st.cache_data
def load_baseline_metrics() -> dict:
    return _load_json("processed/baseline_metrics.json")


# --------------------------------------------------------------------------
# Derived joins (read-only recombination of the files above - no modeling)
# --------------------------------------------------------------------------

@st.cache_data
def build_plant_state_map() -> pd.Series:
    """WRI plant_id -> state, via plant_name_mapping_REVIEW.csv (the same
    join key Phase 3-5 use) and the rail-clean panel's corrected state
    column. Index: plant_id. Only covers plants with a confirmed WRI match."""
    panel = load_rail_clean_panel()
    mapping = load_plant_name_mapping()
    nodes = load_plant_nodes()

    confirmed = mapping[mapping["confirmed_wri_name"].notna() & (mapping["confirmed_wri_name"].str.strip() != "")]
    confirmed = confirmed[confirmed["cea_name"].isin(panel["plant_name"])]
    states = panel[["plant_name", "state"]].drop_duplicates("plant_name").set_index("plant_name")["state"]

    merged = confirmed.merge(nodes[["plant_id", "name"]], left_on="confirmed_wri_name", right_on="name", how="inner")
    merged["state"] = merged["cea_name"].map(states)
    return merged.drop_duplicates("plant_id").set_index("plant_id")["state"]


@st.cache_data
def build_shipments_with_coords():
    """Phase 3's 441 shipments (lp_solution.csv) joined to plant and mine
    coordinates for mapping. Returns (shipments_df, n_failed_mine_joins).

    JOIN WRINKLE: lp_solution.csv's mine_id includes synthetic IDs of the
    form XM<hash>, created during Phase 3's candidate-list widening - these
    do not exist in the mines Excel file. Joining on mine_id would silently
    drop every synthetic-ID shipment. Join on mine_name (normalized) instead,
    and report any shipment whose mine name still fails to match, rather
    than silently dropping it."""
    sol = load_lp_solution().copy()
    nodes = load_plant_nodes()
    mines = load_mines()

    sol = sol.merge(
        nodes[["plant_id", "latitude", "longitude"]].rename(columns={"latitude": "plant_lat", "longitude": "plant_lon"}),
        on="plant_id", how="left",
    )

    sol["_mine_name_norm"] = sol["mine_name"].astype(str).str.strip().str.upper()
    mines["_mine_name_norm"] = mines["Mine Name"].astype(str).str.strip().str.upper()
    mine_coords = mines.drop_duplicates("_mine_name_norm")[["_mine_name_norm", "Latitude", "Longitude"]].rename(
        columns={"Latitude": "mine_lat", "Longitude": "mine_lon"}
    )
    sol = sol.merge(mine_coords, on="_mine_name_norm", how="left")

    n_failed = int(sol["mine_lat"].isna().sum())
    return sol, n_failed


@st.cache_data
def shortfall_days_at_threshold(threshold: float) -> dict:
    """Recount matched-threshold shortfall plant-days from the ALREADY
    SIMULATED sim_ratio column at an arbitrary threshold - purely a
    re-count of an existing column, not a re-solve. Returns the same shape
    of comparison Phase 4 reports at its shipped threshold (0.25)."""
    traj = load_trajectories()
    flag = traj["sim_ratio"] < threshold
    matched_days = int(flag.sum())
    real_days = int(traj["real_is_critical"].sum())
    total_plant_days = len(traj)
    return {
        "matched_days": matched_days,
        "real_days": real_days,
        "total_plant_days": total_plant_days,
        "pct_change": 100 * (matched_days - real_days) / real_days if real_days else float("nan"),
    }


@st.cache_data
def threshold_sensitivity_curve() -> pd.DataFrame:
    """Shortfall-day count as a function of threshold, swept over a range -
    the data behind the Model Results page's threshold slider chart."""
    import numpy as np
    traj = load_trajectories()
    thresholds = np.arange(0.05, 0.81, 0.01)
    rows = [{"threshold": t, "matched_days": int((traj["sim_ratio"] < t).sum())} for t in thresholds]
    return pd.DataFrame(rows)


@st.cache_data
def b2_capacity_cut_curve() -> pd.DataFrame:
    """B2 fleet-wide capacity-cut scenarios (10/20/30/40%), sorted, with the
    delta between consecutive cut levels - used to find the breaking point
    dynamically rather than hardcoding '30-40%' in the app."""
    import re
    summary = load_scenario_summary()
    rows = []
    for name, r in summary["scenarios"].items():
        m = re.match(r"B2_capacity_cut_(\d+)pct", name)
        if m:
            rows.append({"cut_pct": int(m.group(1)), "shortfall_days": r["total_shortfall_days_raw"],
                         "cost_inr": r["total_cost_inr"]})
    df = pd.DataFrame(rows).sort_values("cut_pct").reset_index(drop=True)
    df["delta_vs_prev"] = df["shortfall_days"].diff()
    return df


def find_breaking_point(curve: pd.DataFrame):
    """Returns (low_pct, high_pct, delta) for the step with the largest
    jump in shortfall-days - the empirical 'breaking point'."""
    valid = curve.dropna(subset=["delta_vs_prev"])
    if valid.empty:
        return None
    idx = valid["delta_vs_prev"].idxmax()
    row = curve.loc[idx]
    prev_row = curve.loc[idx - 1]
    return int(prev_row["cut_pct"]), int(row["cut_pct"]), int(row["delta_vs_prev"])


# --------------------------------------------------------------------------
# Caveat components - call these ON EVERY PAGE that shows the number(s)
# they qualify, not just on the Method & Caveats page.
# --------------------------------------------------------------------------

def caveat_foresight():
    st.warning(
        "**Perfect foresight.** This model knows all 58 days of demand before making "
        "day-1 decisions. Every shortfall/stockout comparison here is an idealized "
        "upper bound on what optimization could achieve, not an operationally "
        "achievable target under real forecast uncertainty."
    )


def caveat_scope():
    st.caption(
        "Scope: 102-103 of 138 rail-fed plants — the 31 without a WRI coordinate "
        "match (~2021 snapshot; mostly plants commissioned after it, e.g. Ghatampur, "
        "Khargone, Jawaharpur, Khurja, Buxar) are excluded entirely, not modeled as "
        "unconstrained."
    )


def caveat_tariff(value: float = TARIFF_DEFAULT):
    st.caption(
        f"Tariff used: ₹{value:.2f}/tonne-km — a **placeholder**, not a sourced real "
        f"freight rate. Every rupee figure on this page scales linearly with it."
    )


def caveat_illustrative_scenarios():
    st.caption(
        "Scenarios are **illustrative, not probabilistic** — no likelihood is attached "
        "to any of them. \"Plants X/Y/Z go critical under a 30% capacity cut\" is a "
        "statement about model sensitivity, not a forecast that it will happen."
    )
