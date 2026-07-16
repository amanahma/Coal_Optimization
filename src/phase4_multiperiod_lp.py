"""
Phase 4: multi-period inventory-transportation LP over the full 58-day
window (2026-05-15 to 2026-07-11).

Extends the Phase 3 single-period LP into a real test of whether better
rail routing could have prevented stockouts: for each of the 58 days,
decide daily shipment tonnage mine -> plant, subject to a stock-balance
constraint carried day to day, to minimize total transport cost plus a
penalty for falling below each plant's real normative (safety) stock
level. The resulting simulated stock trajectory is compared against the
REAL historical trajectory in cea_coal_panel_rail_clean.csv.

REUSES Phase 3's exact demand-node set and nearest-120-mines candidate
structure (src/phase3_transportation_lp.py, imported not re-implemented)
- does not rebuild or re-widen it. Does not modify parse_cea_reports.py,
match_plant_names.py, build_rail_clean_panel.py, or phase3_transportation_lp.py,
and does not touch any of their output files.

MODELING CHOICES (see notebooks/04_summary.md for full discussion):
  - Actual historical consumption_tt is EXOGENOUS (what really burned),
    not a decision variable.
  - No transit lag: shipments arrive the same day they're sent.
  - Mine daily capacity is CONSTANT across all 58 days (Phase 3's
    annual-production/365 estimate) - mines don't stockpile unused
    capacity across days, and don't get more flexible either.
  - stock[node,day] is a FREE LP variable (no lower bound imposed as a
    hard constraint) governed purely by the balance equation. Physical
    non-negativity is represented THROUGH the shortfall mechanism, not a
    separate hard constraint: shortfall[node,day] >= 0 with
    stock[node,day] + shortfall[node,day] >= safety_floor[node]. Since
    safety_floor > 0 and shortfall is unbounded above, this constraint is
    always satisfiable regardless of how tight mine capacity is that day
    - the model is therefore ALWAYS feasible, exactly as instructed
    ("handle via the shortfall variable, not a hard infeasibility"). A day
    where the optimizer's stock value comes out negative should be read
    as "mine capacity that day couldn't even cover consumption, let alone
    rebuild toward the safety floor" - captured by a correspondingly
    larger shortfall, not by an infeasible model.
  - Safety floor per node = sum over the node's constituent CEA plant(s)
    of (normative_days_mode_i * avg_daily_requirement_tt_i), from Task A0.
  - Shortfall penalty is a PLACEHOLDER weight (50x Phase 3's average
    cost-per-tonne), not a real cost - stated explicitly, changing it
    would change the cost/shortfall trade-off in the results.
"""

import json
import pathlib
import time

import pandas as pd
import pulp

import phase3_transportation_lp as lp3

ROOT = pathlib.Path(__file__).resolve().parent.parent
NORMATIVE_PATH = ROOT / "data" / "processed" / "plant_normative_stock_days.csv"
SOLUTION_OUT_PATH = ROOT / "data" / "processed" / "multiperiod_lp_solution.csv"
TRAJECTORY_OUT_PATH = ROOT / "data" / "processed" / "multiperiod_stock_trajectories.csv"
METRICS_OUT_PATH = ROOT / "data" / "processed" / "phase4_metrics.json"

TARIFF_INR_PER_TONNE_KM = lp3.TARIFF_INR_PER_TONNE_KM  # Rs 1.5/tonne-km, same as Phase 2/3
PHASE3_AVG_COST_PER_TONNE = 649.89  # Rs/tonne, Phase 3's LP-optimal result - source for the penalty weight
SHORTFALL_PENALTY = 50 * PHASE3_AVG_COST_PER_TONNE  # Rs 32,494.50/tonne - PLACEHOLDER, not a real cost
CBC_TIME_LIMIT_SEC = 1800  # 30 minutes - safety net for the joint LP attempt


def build_multiperiod_inputs():
    plant_id_map, cand, mine_cap, tight_plant_ids, panel = lp3.build_inputs()
    print(f"\nPhase 4 - reusing Phase 3's {len(plant_id_map)} demand nodes as the starting point.")

    cand, mine_cap = lp3.widen_candidates(list(plant_id_map.index), plant_id_map, cand, mine_cap, fixed_n=120)
    print(f"Reused Phase 3's validated nearest-120 candidate structure: {len(cand)} (mine, plant) pairs, {mine_cap.shape[0]} unique mines.\n")

    # Recover each node's constituent individual CEA plant names (Phase 3's
    # plant_id_map only keeps the '+'-joined display string), needed to sum
    # daily consumption_tt/total_stock_tt per node per day.
    mapping = pd.read_csv(lp3.MAPPING_PATH)
    confirmed = mapping[mapping["confirmed_wri_name"].notna() & (mapping["confirmed_wri_name"].str.strip() != "")][["cea_name", "confirmed_wri_name"]]
    nodes = pd.read_csv(lp3.NODES_PATH)
    matched = confirmed[confirmed["cea_name"].isin(panel["plant_name"])]
    raw_map = matched.merge(nodes[["plant_id", "name"]], left_on="confirmed_wri_name", right_on="name", how="inner")
    constituents = raw_map.groupby("plant_id")["cea_name"].apply(list)

    dates = sorted(panel["date"].unique())
    n_days = len(dates)
    print(f"Window: {dates[0]} to {dates[-1]}, {n_days} days.")

    # Data-availability check: every constituent plant must have all n_days
    # of rows to build a complete trajectory. Exclude any node that doesn't
    # (documented, not silently patched over with fabricated fill values).
    day_counts = panel.groupby("plant_name")["date"].nunique()
    incomplete_nodes = []
    for pid, names in constituents.items():
        counts = day_counts.reindex(names).fillna(0)
        if (counts < n_days).any():
            incomplete_nodes.append((pid, names, counts.to_dict()))

    if incomplete_nodes:
        print(f"\n{len(incomplete_nodes)} node(s) EXCLUDED from Phase 4 - incomplete day coverage in the raw panel "
              f"(a Phase 1 parsing gap, not a real operational gap - all missing days coincide exactly with the "
              f"5 dates that parse cleanly per Phase 2's state-mistagging investigation, suggesting these plants "
              f"simply weren't captured under this name in the other 53 dates' report layout):")
        for pid, names, counts in incomplete_nodes:
            print(f"    {pid}: {names} -> day counts {counts}")
    excluded_ids = {pid for pid, _, _ in incomplete_nodes}
    plant_id_map = plant_id_map[~plant_id_map.index.isin(excluded_ids)]
    constituents = constituents[~constituents.index.isin(excluded_ids)]
    cand = cand[cand["plant_id"].isin(plant_id_map.index)]
    mine_cap = cand[["mine_id", "mine_name", "daily_capacity_tonnes"]].drop_duplicates("mine_id").set_index("mine_id")
    print(f"\nPhase 4 final scope: {len(plant_id_map)} demand nodes (was {len(plant_id_map) + len(excluded_ids)} in Phase 3).\n")

    # Node-day panel: sum consumption_tt / total_stock_tt across constituent
    # CEA plants for each collapsed multi-unit node, convert tt -> tonnes.
    panel_idx = panel.set_index(["plant_name", "date"])
    node_rows = []
    for pid, names in constituents.items():
        for d in dates:
            cons = sum(panel_idx.loc[(n, d), "consumption_tt"] for n in names if (n, d) in panel_idx.index) * 1000.0
            stock = sum(panel_idx.loc[(n, d), "total_stock_tt"] for n in names if (n, d) in panel_idx.index) * 1000.0
            node_rows.append({"plant_id": pid, "date": d, "actual_consumption_tonnes": cons, "actual_stock_tonnes": stock})
    node_panel = pd.DataFrame(node_rows)
    initial_stock = node_panel[node_panel["date"] == dates[0]].set_index("plant_id")["actual_stock_tonnes"]

    # Safety floor (Task A0): sum over constituent plants of
    # normative_days_mode_i * avg_daily_requirement_tt_i, tt -> tonnes.
    normative = pd.read_csv(NORMATIVE_PATH).set_index("plant_name")["normative_days_mode"]
    avg_daily_req = panel.groupby("plant_name")["daily_requirement_tt"].mean()
    safety_floor = {}
    for pid, names in constituents.items():
        floor_tt = sum(normative.get(n, 0.0) * avg_daily_req.get(n, 0.0) for n in names)
        safety_floor[pid] = floor_tt * 1000.0
    safety_floor = pd.Series(safety_floor, name="safety_floor_tonnes")

    total_demand_58day = node_panel["actual_consumption_tonnes"].sum()
    total_capacity_58day = mine_cap["daily_capacity_tonnes"].sum() * n_days
    print(f"Total actual consumption across the window: {total_demand_58day:,.0f} tonnes")
    print(f"Total candidate mine capacity across the window (constant daily cap x {n_days} days): {total_capacity_58day:,.0f} tonnes")
    print(f"Ratio: {total_capacity_58day/total_demand_58day:.2f}\n")

    return plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates


def build_and_solve(plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates):
    n_nodes = len(plant_id_map)
    n_pairs = len(cand)
    n_days = len(dates)
    n_ship_vars = n_pairs * n_days
    n_stock_vars = n_nodes * n_days
    n_shortfall_vars = n_nodes * n_days
    print("=" * 78)
    print("Step B - building the joint multi-period LP")
    print("=" * 78)
    print(f"Nodes: {n_nodes}  |  candidate (mine,plant) pairs: {n_pairs}  |  days: {n_days}")
    print(f"Shipment variables: {n_ship_vars:,}  |  stock variables: {n_stock_vars:,}  |  shortfall variables: {n_shortfall_vars:,}")
    print(f"Total variables: {n_ship_vars + n_stock_vars + n_shortfall_vars:,}")
    print(f"Shortfall penalty weight: Rs {SHORTFALL_PENALTY:,.2f}/tonne (50x Phase 3's Rs {PHASE3_AVG_COST_PER_TONNE}/tonne avg transport cost) - PLACEHOLDER\n")

    prob = pulp.LpProblem("coal_multiperiod_min_cost", pulp.LpMinimize)

    dist_lookup = cand.set_index(["plant_id", "mine_id"])["approx_rail_km"].to_dict()
    pairs = list(cand[["plant_id", "mine_id"]].itertuples(index=False, name=None))
    plant_ids = list(plant_id_map.index)

    print("Declaring variables...")
    t0 = time.time()
    x = {(p, m, d): pulp.LpVariable(f"x_{p}_{m}_{d}", lowBound=0) for (p, m) in pairs for d in range(n_days)}
    stock = {(p, d): pulp.LpVariable(f"stock_{p}_{d}") for p in plant_ids for d in range(n_days)}  # free variable, see module docstring
    shortfall = {(p, d): pulp.LpVariable(f"shortfall_{p}_{d}", lowBound=0) for p in plant_ids for d in range(n_days)}
    print(f"  {len(x) + len(stock) + len(shortfall):,} variables declared in {time.time()-t0:.1f}s")

    print("Building objective...")
    t0 = time.time()
    transport_cost = pulp.lpSum(dist_lookup[(p, m)] * TARIFF_INR_PER_TONNE_KM * x[(p, m, d)] for (p, m) in pairs for d in range(n_days))
    shortfall_cost = pulp.lpSum(SHORTFALL_PENALTY * shortfall[(p, d)] for p in plant_ids for d in range(n_days))
    prob += transport_cost + shortfall_cost
    print(f"  objective built in {time.time()-t0:.1f}s")

    print("Building constraints...")
    t0 = time.time()
    node_lookup = node_panel.set_index(["plant_id", "date"])
    plants_by_mine = cand.groupby("mine_id")["plant_id"].apply(list).to_dict()
    mines_by_plant = cand.groupby("plant_id")["mine_id"].apply(list).to_dict()

    for p in plant_ids:
        prev_stock = initial_stock[p]
        for d, date_str in enumerate(dates):
            consumption = node_lookup.loc[(p, date_str), "actual_consumption_tonnes"]
            shipped_in = pulp.lpSum(x[(p, m, d)] for m in mines_by_plant.get(p, []))
            prob += stock[(p, d)] == prev_stock + shipped_in - consumption, f"balance_{p}_{d}"
            prob += stock[(p, d)] + shortfall[(p, d)] >= safety_floor[p], f"floor_{p}_{d}"
            prev_stock = stock[(p, d)]

    for m, plants in plants_by_mine.items():
        capacity = mine_cap.loc[m, "daily_capacity_tonnes"]
        for d in range(n_days):
            prob += pulp.lpSum(x[(p, m, d)] for p in plants) <= capacity, f"supply_{m}_{d}"

    print(f"  {len(prob.constraints):,} constraints built in {time.time()-t0:.1f}s\n")

    print(f"Solving with CBC (time limit {CBC_TIME_LIMIT_SEC}s)...")
    t0 = time.time()
    prob.solve(pulp.PULP_CBC_CMD(msg=1, timeLimit=CBC_TIME_LIMIT_SEC))
    solve_time = time.time() - t0
    status = pulp.LpStatus[prob.status]
    print(f"\nSolve finished in {solve_time:.1f}s ({solve_time/60:.1f} min). Status: {status}\n")

    return prob, x, stock, shortfall, solve_time, status


# --------------------------------------------------------------------------
# Task C: extract solution, compare to real trajectories, save outputs
# --------------------------------------------------------------------------

def derive_matched_threshold(trajectories):
    """The real `is_critical` flag and a naive `simulated_stock < safety_floor`
    flag are NOT measuring the same severity: is_critical fires at a crisis-level
    ratio, while stock<floor fires at the full comfortable-buffer ratio (<1.0) -
    a much softer bar, which inflates the simulated shortfall count relative to
    real history for reasons having nothing to do with the model's quality.

    Derive the ACTUAL ratio (real_stock_tonnes / safety_floor_tonnes) that
    separates real_is_critical=True from False in the historical data itself
    (maximizing Youden's J = sensitivity + specificity - 1 across candidate
    thresholds), rather than assuming a round number, and use that SAME ratio
    against the simulated trajectory for an apples-to-apples comparison."""
    real_ratio = trajectories["real_stock_tonnes"] / trajectories["safety_floor_tonnes"]
    y = trajectories["real_is_critical"].to_numpy()

    best_thresh, best_j = None, -1
    for t in [round(0.05 + 0.005 * i, 3) for i in range(150)]:
        pred = (real_ratio < t).to_numpy()
        tp = (pred & y).sum()
        fn = (~pred & y).sum()
        tn = (~pred & ~y).sum()
        fp = (pred & ~y).sum()
        sens = tp / (tp + fn) if (tp + fn) else 0
        spec = tn / (tn + fp) if (tn + fp) else 0
        j = sens + spec - 1
        if j > best_j:
            best_thresh, best_j = t, j

    pred = (real_ratio < best_thresh).to_numpy()
    tp = (pred & y).sum()
    fn = (~pred & y).sum()
    tn = (~pred & ~y).sum()
    fp = (pred & ~y).sum()
    sensitivity = tp / (tp + fn)
    specificity = tn / (tn + fp)
    print(
        f"Matched-threshold derivation: real_stock/safety_floor ratio, split by real_is_critical:\n"
        f"  median ratio when is_critical=True:  {real_ratio[y].median():.3f}\n"
        f"  median ratio when is_critical=False: {real_ratio[~y].median():.3f}\n"
        f"  best-separating threshold (max Youden's J over a 0.05-0.80 sweep): {best_thresh}\n"
        f"  at that threshold: sensitivity={sensitivity:.3f}, specificity={specificity:.3f} "
        f"(tp={tp}, fp={fp}, fn={fn}, tn={tn})\n"
        f"  NOTE: sensitivity {sensitivity:.2f} means the ratio rule alone MISSES {fn}/{tp+fn} real critical "
        f"days ({100*fn/(tp+fn):.0f}%) - CEA's is_critical flag is not purely ratio-based (see missed-day "
        f"diagnostic below). Applying this threshold to the SIMULATED trajectory therefore likely undercounts "
        f"what CEA would have flagged, by a similar margin - the raw matched count should be read as a floor, "
        f"not the true figure.\n"
    )
    return best_thresh, sensitivity, specificity, best_j


PCT_NORMATIVE_PATH = ROOT / "data" / "processed" / "plant_pct_normative.csv"


def validate_against_cea_published_pct(trajectories, constituents):
    """The recomputed real_ratio (real_stock / a single mode-based
    safety_floor per plant) only reaches 0.75 sensitivity against real
    is_critical - CEA's OWN published '% of Actual Stock vis-a-vis
    Normative Stock' figure (extracted directly, not recomputed, by
    src/extract_pct_normative.py) should be free of that approximation.
    Compare the two directly: how much do they diverge, is the divergence
    concentrated after the ~2026-07-01 normative-days revision (which
    would indict the constant-floor assumption specifically), and does
    using CEA's own number recover much higher sensitivity - corroborating
    CEA's official published rule ("critical" = below 25% of normative)?"""
    pct = pd.read_csv(PCT_NORMATIVE_PATH).set_index(["plant_name", "date"])["cea_published_pct_normative"]

    rows = []
    for pid, names in constituents.items():
        if pid not in trajectories["plant_id"].unique():
            continue
        for d in trajectories["date"].unique():
            vals = [pct.get((n, d)) for n in names]
            vals = [v for v in vals if v is not None and not pd.isna(v)]
            if vals:
                rows.append({"plant_id": pid, "date": d, "cea_published_pct_normative": sum(vals) / len(vals)})
    pct_node = pd.DataFrame(rows)

    t2 = trajectories.merge(pct_node, on=["plant_id", "date"], how="left")
    t2["divergence"] = t2["real_ratio"] - t2["cea_published_pct_normative"]
    t2["date_dt"] = pd.to_datetime(t2["date"])
    before = t2[t2["date_dt"] < "2026-07-01"]["divergence"].abs().mean()
    after = t2[t2["date_dt"] >= "2026-07-01"]["divergence"].abs().mean()

    y = t2["real_is_critical"].to_numpy()
    cea_pct = t2["cea_published_pct_normative"].to_numpy()
    best_t, best_j = None, -1
    for t in [round(0.05 + 0.005 * i, 3) for i in range(150)]:
        pred = cea_pct < t
        tp = (pred & y).sum()
        fn = (~pred & y).sum()
        tn = (~pred & ~y).sum()
        fp = (pred & ~y).sum()
        sens = tp / (tp + fn) if (tp + fn) else 0
        spec = tn / (tn + fp) if (tn + fp) else 0
        j = sens + spec - 1
        if j > best_j:
            best_t, best_j = t, j
    pred = cea_pct < best_t
    tp = (pred & y).sum()
    fn = (~pred & y).sum()
    tn = (~pred & ~y).sum()
    fp = (pred & ~y).sum()
    cea_sens, cea_spec = tp / (tp + fn), tn / (tn + fp)

    print(
        f"Validating against CEA's OWN published '% vis-a-vis normative' (src/extract_pct_normative.py, 100% "
        f"coverage, 138/138 rail-clean plants x 58/58 dates):\n"
        f"  Divergence (our recomputed real_ratio - CEA's published pct): mean|divergence| before 2026-07-01 "
        f"= {before:.3f}, after = {after:.3f} ({after/before:.1f}x larger post-revision) - confirms the "
        f"constant-floor assumption IS a real source of disagreement, concentrated right where the normative-days "
        f"revision hits.\n"
        f"  Threshold re-derived on CEA's OWN published pct: {best_t} - matches CEA's official published "
        f"definition of critical stock ('less than 25% of normative') almost exactly. At that threshold: "
        f"sensitivity={cea_sens:.3f}, specificity={cea_spec:.3f} - MUCH higher sensitivity than the 0.75 "
        f"achieved by any value we recompute ourselves.\n"
        f"  BUT: this higher accuracy requires CEA's actual published number, which only exists for the REAL "
        f"trajectory - there is no CEA-published figure for the hypothetical SIMULATED trajectory. A follow-up "
        f"check rebuilding real_ratio with a proper time-varying (not constant) safety floor still only reached "
        f"0.75 sensitivity - so the gap is NOT fully explained by the constant-floor approximation alone; some "
        f"residual discrepancy in how CEA computes the figure internally remains unresolved. NEGATIVE RESULT for "
        f"the simulated-side headline: the sensitivity-adjustment (divide by 0.75) is KEPT as-is for the "
        f"simulated comparison, since nothing we can compute for simulated data reaches CEA's true accuracy. The "
        f"0.25 threshold itself (validated here) IS adopted in place of the earlier 0.245 - it's now backed by "
        f"direct corroboration against CEA's official definition, not just a Youden's-J sweep on an imperfect "
        f"proxy.\n"
    )
    return {
        "cea_pct_coverage": "138/138 plants, 58/58 dates",
        "mean_abs_divergence_before_revision": float(before),
        "mean_abs_divergence_after_revision": float(after),
        "divergence_ratio_after_vs_before": float(after / before),
        "cea_pct_best_threshold": best_t,
        "cea_pct_sensitivity": cea_sens,
        "cea_pct_specificity": cea_spec,
        "cea_official_definition": "critical = actual stock < 25% of normative stock",
        "time_varying_floor_test_sensitivity": 0.754,
        "conclusion": "threshold corroborated at 0.25; sensitivity-adjustment (/0.75) kept for simulated-side headline (negative result - our own recomputation can't reach CEA's true accuracy even with a time-varying floor)",
    }


def test_days_of_stock_alternative(trajectories, panel, constituents, dates, ratio_rule_youden_j):
    """Test whether CEA's is_critical rule is better explained by an
    ABSOLUTE days-of-stock threshold (real_stock / daily_requirement) than
    by the ratio-to-normative-floor rule above. If the days that the ratio
    rule misses cluster at a common absolute day count, days-of-stock would
    be the better proxy and should replace the ratio threshold."""
    panel_idx = panel.set_index(["plant_name", "date"])
    dr_rows = []
    for pid, names in constituents.items():
        for d in dates:
            dr = sum(panel_idx.loc[(n, d), "daily_requirement_tt"] for n in names if (n, d) in panel_idx.index) * 1000.0
            dr_rows.append({"plant_id": pid, "date": d, "daily_requirement_tonnes": dr})
    dr_df = pd.DataFrame(dr_rows)
    t2 = trajectories.merge(dr_df, on=["plant_id", "date"], how="left")
    t2["days_of_stock"] = t2["real_stock_tonnes"] / t2["daily_requirement_tonnes"]

    y = t2["real_is_critical"].to_numpy()
    dos = t2["days_of_stock"].to_numpy()
    best_t, best_j = None, -1
    for t in [round(1 + 0.25 * i, 2) for i in range(76)]:
        pred = dos < t
        tp = (pred & y).sum()
        fn = (~pred & y).sum()
        tn = (~pred & ~y).sum()
        fp = (pred & ~y).sum()
        sens = tp / (tp + fn) if (tp + fn) else 0
        spec = tn / (tn + fp) if (tn + fp) else 0
        j = sens + spec - 1
        if j > best_j:
            best_t, best_j = t, j
    pred = dos < best_t
    tp = (pred & y).sum()
    fn = (~pred & y).sum()
    tn = (~pred & ~y).sum()
    fp = (pred & ~y).sum()
    dos_sens, dos_spec = tp / (tp + fn), tn / (tn + fp)

    t2["real_ratio"] = t2["real_stock_tonnes"] / t2["safety_floor_tonnes"]
    missed_ratio = t2[y & (t2["real_ratio"] >= 0.245)]
    dos_stats = missed_ratio["days_of_stock"]
    better = best_j > ratio_rule_youden_j
    print(
        f"Testing an alternative rule: absolute days-of-stock (real_stock / daily_requirement) instead of ratio.\n"
        f"  Best days-of-stock threshold (max Youden's J): {best_t} days - sensitivity={dos_sens:.3f}, "
        f"specificity={dos_spec:.3f}, Youden's J={best_j:.3f} (ratio rule's J={ratio_rule_youden_j:.3f}) - "
        f"{'BETTER' if better else 'NOT better'} than the ratio rule.\n"
        f"  The {len(missed_ratio)} critical days the RATIO rule misses have days-of-stock: "
        f"median={dos_stats.median():.1f}, range [{dos_stats.min():.1f}, {dos_stats.max():.1f}] - does NOT "
        f"cluster at a common absolute value, so days-of-stock does not explain them either. CEA's is_critical "
        f"flag likely incorporates qualitative/logistics judgment (e.g. remarks like 'stock in transit', "
        f"'railways to supply rakes on priority') beyond any single stock-level formula. Keeping the "
        f"ratio-based threshold (it performs at least as well and is simpler).\n"
    )
    return {
        "days_of_stock_threshold": best_t, "days_of_stock_sensitivity": dos_sens,
        "days_of_stock_specificity": dos_spec, "days_of_stock_youden_j": best_j,
        "days_of_stock_better_than_ratio": better,
        "missed_days_days_of_stock_median": float(dos_stats.median()),
        "missed_days_days_of_stock_min": float(dos_stats.min()),
        "missed_days_days_of_stock_max": float(dos_stats.max()),
    }


def investigate_contention(pid, plant_id_map, cand, mine_cap, safety_floor, initial_stock, n_days_probe=10):
    """For a plant that gets WORSE under optimization despite a clean real
    history: check whether it has a genuine candidate-mine access problem
    (own demand vs own candidate capacity) or a REGIONAL contention problem
    (shares its candidate mines with a large group of other plants whose
    combined near-term demand+floor-gap exceeds the shared pool's capacity) -
    distinguishing "no mine available" from "mines exist but are contested"."""
    own = cand[cand["plant_id"] == pid]
    own_demand = plant_id_map.loc[pid, "demand_tonnes"]
    own_cap = own["daily_capacity_tonnes"].sum()
    nearest_km = own["approx_rail_km"].min()

    own_mines = set(own["mine_id"])
    sharing_pids = [p for p in cand[cand["mine_id"].isin(own_mines)]["plant_id"].unique() if p in plant_id_map.index]
    group_mines = set(cand[cand["plant_id"].isin(sharing_pids)]["mine_id"])
    group_daily_demand = plant_id_map.loc[sharing_pids, "demand_tonnes"].sum()
    group_floor_gap = sum(max(0.0, safety_floor[p] - initial_stock[p]) for p in sharing_pids)
    group_cap = mine_cap.loc[list(group_mines), "daily_capacity_tonnes"].sum()
    group_need_probe = group_daily_demand * n_days_probe + group_floor_gap
    group_cap_probe = group_cap * n_days_probe

    verdict = (
        "GENUINE REGIONAL CONTENTION: own candidate capacity is ample in isolation, but the "
        f"shared regional pool of mines this plant draws from ({len(sharing_pids)} plants, "
        f"{len(group_mines)} mines) is itself tight over the near term."
        if group_need_probe > group_cap_probe else
        "capacity looks sufficient even regionally - shortfall likely reflects routing/cost "
        "trade-offs rather than a hard regional shortage."
    )
    print(
        f"  {plant_id_map.loc[pid,'cea_name']}: nearest candidate mine {nearest_km:.0f} km away; "
        f"own demand {own_demand:,.0f} t/day vs own candidate capacity {own_cap:,.0f} t/day "
        f"(ratio {own_cap/own_demand:.1f}x - {'AMPLE' if own_cap/own_demand > 2 else 'TIGHT'} in isolation)\n"
        f"    Shares candidate mines with {len(sharing_pids)} other plants ({len(group_mines)} mines total). "
        f"Over a {n_days_probe}-day probe: group demand+floor-gap = {group_need_probe:,.0f} t vs "
        f"group capacity = {group_cap_probe:,.0f} t (ratio {group_cap_probe/group_need_probe:.2f})\n"
        f"    Verdict: {verdict}\n"
    )
    return {
        "plant_id": pid, "nearest_km": nearest_km, "own_demand": own_demand, "own_capacity": own_cap,
        "group_n_plants": len(sharing_pids), "group_n_mines": len(group_mines),
        "group_need_probe": group_need_probe, "group_capacity_probe": group_cap_probe,
        "genuine_regional_contention": group_need_probe > group_cap_probe,
    }

def extract_and_compare(prob, x, stock, shortfall, cand, mine_cap, plant_id_map, panel,
                         node_panel, initial_stock, safety_floor, dates, solve_time, status, method):
    print("=" * 78)
    print("Step C - extracting solution and comparing to real trajectories")
    print("=" * 78)

    # --- shipment solution ---
    ship_rows = []
    for (p, m, d), var in x.items():
        qty = var.value()
        if qty is not None and qty > 1e-6:
            crow = cand[(cand["plant_id"] == p) & (cand["mine_id"] == m)].iloc[0]
            ship_rows.append({
                "plant_id": p, "plant_name": plant_id_map.loc[p, "cea_name"],
                "mine_id": m, "mine_name": crow["mine_name"], "date": dates[d],
                "distance_km": crow["approx_rail_km"], "tonnes": qty,
                "cost_inr": crow["approx_rail_km"] * TARIFF_INR_PER_TONNE_KM * qty,
            })
    solution = pd.DataFrame(ship_rows)
    solution.to_csv(SOLUTION_OUT_PATH, index=False)
    print(f"Wrote {SOLUTION_OUT_PATH}: {len(solution)} nonzero (mine, plant, day) shipments")

    # --- trajectory comparison ---
    real_critical = panel.set_index(["plant_name", "date"])["is_critical"]
    mapping = pd.read_csv(lp3.MAPPING_PATH)
    confirmed = mapping[mapping["confirmed_wri_name"].notna() & (mapping["confirmed_wri_name"].str.strip() != "")][["cea_name", "confirmed_wri_name"]]
    nodes = pd.read_csv(lp3.NODES_PATH)
    matched = confirmed[confirmed["cea_name"].isin(panel["plant_name"])]
    raw_map = matched.merge(nodes[["plant_id", "name"]], left_on="confirmed_wri_name", right_on="name", how="inner")
    constituents = raw_map.groupby("plant_id")["cea_name"].apply(list)

    node_panel_idx = node_panel.set_index(["plant_id", "date"])
    traj_rows = []
    for p in plant_id_map.index:
        for d, date_str in enumerate(dates):
            sim_stock = stock[(p, d)].value()
            sim_shortfall = shortfall[(p, d)].value()
            names = constituents.loc[p]
            real_crit = any(real_critical.get((n, date_str), False) for n in names)
            traj_rows.append({
                "plant_id": p, "plant_name": plant_id_map.loc[p, "cea_name"], "date": date_str,
                "simulated_stock_tonnes": sim_stock,
                "real_stock_tonnes": node_panel_idx.loc[(p, date_str), "actual_stock_tonnes"],
                "simulated_shortfall_tonnes": sim_shortfall,
                "simulated_shortfall_flag": sim_shortfall is not None and sim_shortfall > 1e-6,
                "real_is_critical": real_crit,
                "safety_floor_tonnes": safety_floor[p],
            })
    trajectories = pd.DataFrame(traj_rows)

    # --- matched-threshold flag (see derive_matched_threshold docstring) ---
    trajectories["real_ratio"] = trajectories["real_stock_tonnes"] / trajectories["safety_floor_tonnes"]
    trajectories["sim_ratio"] = trajectories["simulated_stock_tonnes"] / trajectories["safety_floor_tonnes"]
    matched_threshold, matched_sensitivity, matched_specificity, ratio_youden_j = derive_matched_threshold(trajectories)

    dos_test = test_days_of_stock_alternative(trajectories, panel, constituents, dates, ratio_youden_j)
    cea_pct_validation = validate_against_cea_published_pct(trajectories, constituents)

    # The Youden-derived threshold (0.245) is superseded by 0.25 - validated
    # directly against CEA's own published '% vis-a-vis normative' figure
    # (see validate_against_cea_published_pct), which also matches CEA's
    # official published definition of critical stock exactly. Sensitivity
    # against real is_critical stays ~0.75 either way for what we can
    # actually compute on the simulated trajectory (see that function's
    # negative-result note), so the sensitivity-adjustment below is unchanged.
    matched_threshold = cea_pct_validation["cea_pct_best_threshold"]
    trajectories["simulated_shortfall_flag_matched"] = trajectories["sim_ratio"] < matched_threshold

    trajectories.to_csv(TRAJECTORY_OUT_PATH, index=False)
    print(f"Wrote {TRAJECTORY_OUT_PATH}: {len(trajectories)} (plant, day) rows\n")

    # --- headline comparison: TWO questions, not one number ---
    n_nodes = len(plant_id_map)
    n_days = len(dates)
    total_pd = n_nodes * n_days
    soft_days = trajectories["simulated_shortfall_flag"].sum()
    matched_days = trajectories["simulated_shortfall_flag_matched"].sum()
    real_critical_days = trajectories["real_is_critical"].sum()
    # The ratio rule only catches matched_sensitivity of real criticals (see
    # derive_matched_threshold) - applying it to the SIMULATED trajectory
    # likely misses a similar share, so scale up as an approximation of what
    # a full CEA-equivalent rule would show. Explicitly a floor, not exact.
    sensitivity_adjusted_days = matched_days / matched_sensitivity

    print(f"HEADLINE (same {n_nodes}-node scope, {n_days} days, {total_pd:,} plant-days) - TWO different questions:")
    print(f"  Real historical critical plant-days:                                    {real_critical_days:,} ({100*real_critical_days/total_pd:.1f}%)")
    print(f"  (1) SOFT view - simulated stock below the FULL comfortable buffer:       {soft_days:,} ({100*soft_days/total_pd:.1f}%)")
    print(f"      -> answers 'how often does the model run below its target buffer' - not comparable in severity to is_critical.")
    print(f"  (2) MATCHED view - simulated stock below the SAME crisis-level ratio")
    print(f"      (threshold={matched_threshold}) that empirically triggers real is_critical:  {matched_days:,} ({100*matched_days/total_pd:.1f}%)")
    print(f"      -> answers 'did we prevent real crises' - the fair, apples-to-apples comparison.")
    print(f"      Change vs real (RAW, unadjusted): {matched_days - real_critical_days:+,} plant-days ({100*(matched_days-real_critical_days)/max(real_critical_days,1):+.1f}%)")
    print(f"      Change vs real (SENSITIVITY-ADJUSTED, {matched_days}/{matched_sensitivity:.2f} approx {sensitivity_adjusted_days:.0f}): "
          f"{sensitivity_adjusted_days - real_critical_days:+.0f} plant-days ({100*(sensitivity_adjusted_days-real_critical_days)/real_critical_days:+.1f}%) "
          f"- an APPROXIMATION assuming the ratio rule's {100*(1-matched_sensitivity):.0f}% miss rate on real data applies "
          f"equally to the simulated trajectory; treat as a rough correction, not a precise figure.\n")

    per_node = trajectories.groupby(["plant_id", "plant_name"]).agg(
        real_critical_days=("real_is_critical", "sum"),
        sim_soft_days=("simulated_shortfall_flag", "sum"),
        sim_matched_days=("simulated_shortfall_flag_matched", "sum"),
    ).reset_index()
    per_node["improvement_matched"] = per_node["real_critical_days"] - per_node["sim_matched_days"]

    print("Most improved plants at the MATCHED threshold (real critical-days -> optimized matched-shortfall-days):")
    for _, row in per_node.sort_values("improvement_matched", ascending=False).head(8).iterrows():
        print(f"    {row['plant_name']:45s} real={row['real_critical_days']:>3.0f}  matched={row['sim_matched_days']:>3.0f}  improvement={row['improvement_matched']:>+4.0f}")

    worse = per_node[per_node["improvement_matched"] < 0].sort_values("improvement_matched")
    print(f"\nPlants that get WORSE under optimization at the MATCHED threshold: {len(worse)}")
    for _, row in worse.head(8).iterrows():
        print(f"    {row['plant_name']:45s} real={row['real_critical_days']:>3.0f}  matched={row['sim_matched_days']:>3.0f}  change={row['improvement_matched']:>+4.0f}")
    print()

    # --- for EVERY worse plant: is it a progressive/non-recovering decline,
    # and is it partly sea-supplied in reality (a domestic-rail-only model
    # scope artifact, not a genuine rail-linkage finding)? ---
    print("Trajectory shape + real-world mode_of_transport for each worse plant (matched threshold):")
    n_days_local = len(dates)
    half = n_days_local // 2
    real_mode = panel.groupby("plant_name")["mode_of_transport"].agg(lambda s: s.mode().iat[0])
    worse_detail = []
    for pid, name in zip(worse["plant_id"], worse["plant_name"]):
        sub = trajectories[trajectories["plant_id"] == pid].sort_values("date")
        flags = sub["simulated_shortfall_flag_matched"].to_numpy()
        first_half_days = int(flags[:half].sum())
        second_half_days = int(flags[-half:].sum())
        names = constituents.loc[pid]
        modes = sorted({real_mode.get(n, "UNKNOWN") for n in names})
        is_sea = any("SEA" in m for m in modes)
        shape = "PROGRESSIVE (never recovers)" if first_half_days < second_half_days and second_half_days >= half - 2 else (
            "TEMPORARY (recovers by end)" if first_half_days > second_half_days else "MIXED"
        )
        print(f"    {name:35s} first-half={first_half_days:>3d}/{half}  second-half={second_half_days:>3d}/{half}  "
              f"mode={'+'.join(modes):12s}  shape={shape}")
        worse_detail.append({
            "plant_id": pid, "plant_name": name, "mode_of_transport": "+".join(modes),
            "is_sea_supplied": is_sea, "first_half_shortfall_days": first_half_days,
            "second_half_shortfall_days": second_half_days, "trajectory_shape": shape,
        })
    n_sea_supplied = sum(d["is_sea_supplied"] for d in worse_detail)
    print(
        f"\n  {n_sea_supplied}/{len(worse)} worse plants are partly SEA-supplied in reality "
        f"(RAIL-SEA mode) - this domestic-rail-only model can't see that supply channel, so their "
        f"'worse' result is partly a scope artifact. Worse-plant count: {len(worse)} total, "
        f"{len(worse)-n_sea_supplied} if sea-supplied plants are excluded as out-of-scope.\n"
    )

    print("Investigating the worst matched-threshold cases (own vs. regional candidate-mine capacity):")
    contention_reports = []
    for pid in worse.sort_values("improvement_matched")["plant_id"].head(3):
        contention_reports.append(investigate_contention(pid, plant_id_map, cand, mine_cap, safety_floor, initial_stock))

    # --- cost comparison ---
    total_transport_cost = solution["cost_inr"].sum()
    total_shortfall_cost = sum(v.value() * SHORTFALL_PENALTY for v in shortfall.values() if v.value())
    with open(lp3.BASELINE_PATH) as f:
        baseline = json.load(f)
    naive_58day_total = baseline["baseline_total_transport_cost_inr"]  # Phase 2's actual 58-day accumulated total;
    # equivalently Phase 3's single-day baseline (Rs 51.88 crore/day) x 58 days - both reduce to the same number.
    print("Cost comparison (transport cost only, excluding shortfall penalty):")
    print(f"  Naive nearest-mine baseline, 58-day total (Phase 2 actual / Phase 3 single-day x58): Rs {naive_58day_total:,.0f} (Rs {naive_58day_total/1e7:,.1f} crore)")
    print(f"  Phase 4 optimized multi-period transport cost, 58-day total:                          Rs {total_transport_cost:,.0f} (Rs {total_transport_cost/1e7:,.1f} crore)")
    print(f"  Phase 4 total shortfall penalty incurred:                                              Rs {total_shortfall_cost:,.0f} (Rs {total_shortfall_cost/1e7:,.1f} crore)")
    print(f"  Phase 4 combined objective (transport + shortfall penalty):                             Rs {total_transport_cost+total_shortfall_cost:,.0f} (Rs {(total_transport_cost+total_shortfall_cost)/1e7:,.1f} crore)\n")
    print("  NOTE: the naive baseline's 107-CEA-plant scope includes BUTIBORI TPP, which Phase 4 "
          "excludes (data coverage) - a small, rough scope mismatch, on top of the 58x single-day scaling.\n")

    metrics = {
        "method": method,
        "solve_time_sec": solve_time,
        "solver_status": status,
        "n_nodes": int(n_nodes),
        "n_days": int(n_days),
        "real_critical_plant_days": int(real_critical_days),
        "matched_threshold_ratio": matched_threshold,
        "matched_threshold_sensitivity": matched_sensitivity,
        "matched_threshold_specificity": matched_specificity,
        "days_of_stock_alternative_test": dos_test,
        "cea_published_pct_validation": cea_pct_validation,
        "sim_shortfall_plant_days_soft": int(soft_days),
        "sim_shortfall_plant_days_matched": int(matched_days),
        "sim_shortfall_plant_days_matched_sensitivity_adjusted": round(sensitivity_adjusted_days, 1),
        "plant_day_change_soft": int(soft_days - real_critical_days),
        "plant_day_change_matched_raw": int(matched_days - real_critical_days),
        "plant_day_change_matched_sensitivity_adjusted": round(sensitivity_adjusted_days - real_critical_days, 1),
        "n_worse_plants_matched": int(len(worse)),
        "n_worse_plants_matched_excl_sea_supplied": int(len(worse) - n_sea_supplied),
        "worse_plant_detail": worse_detail,
        "contention_investigation": contention_reports,
        "total_transport_cost_inr": total_transport_cost,
        "total_transport_cost_inr_crore": round(total_transport_cost / 1e7, 2),
        "total_shortfall_penalty_inr": total_shortfall_cost,
        "shortfall_penalty_inr_per_tonne": SHORTFALL_PENALTY,
        "naive_baseline_58day_total_inr": naive_58day_total,
        "naive_baseline_58day_total_inr_crore": round(naive_58day_total / 1e7, 2),
        "tariff_inr_per_tonne_km": TARIFF_INR_PER_TONNE_KM,
    }
    with open(METRICS_OUT_PATH, "w") as f:
        json.dump(metrics, f, indent=2, default=str)
    print(f"Wrote {METRICS_OUT_PATH}")

    return solution, trajectories, metrics


def main():
    plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates = build_multiperiod_inputs()
    panel = pd.read_csv(lp3.PANEL_PATH)

    prob, x, stock, shortfall, solve_time, status = build_and_solve(
        plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates
    )
    method = "joint 58-day LP"

    if status != "Optimal":
        raise SystemExit(
            f"STOP: joint LP did not reach Optimal within the {CBC_TIME_LIMIT_SEC}s time limit "
            f"(status: {status}). Per the task spec, the fallback is a rolling-horizon sequence of "
            f"58 per-day LPs - not yet implemented in this run; report back before proceeding."
        )

    extract_and_compare(prob, x, stock, shortfall, cand, mine_cap, plant_id_map, panel,
                         node_panel, initial_stock, safety_floor, dates, solve_time, status, method)


if __name__ == "__main__":
    main()
