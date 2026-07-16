"""
Phase 5: scenario analysis on top of the Phase 4 multi-period model.

Imports Phase 4's model (src/phase4_multiperiod_lp.py) rather than
re-implementing it - the base case here must be provably identical to
Phase 4's shipped result. Every scenario varies exactly ONE input
(a mine's capacity, all mines' capacity, all plants' demand, or the
candidate-mine distance cap) so the resulting change in shortfall/cost is
attributable to that one thing. Does not modify Phase 1-4 scripts or
their output files.

Uses the SAME matched-threshold ratio (0.25) and sensitivity (0.75) that
shipped in Phase 4's phase4_metrics.json - not re-derived here.

Structural note (from the task): Phase 4's shortfall variables are
unbounded above zero, so no scenario here can make the LP infeasible. A
shock always shows up as more shortfall plant-days and higher cost, never
as a solver failure - that's what makes a clean scenario comparison
possible without per-scenario infeasibility handling.
"""

import json
import pathlib
import time

import pandas as pd
import pulp

import phase3_transportation_lp as lp3
import phase4_multiperiod_lp as lp4

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS_PATH = ROOT / "data" / "processed" / "scenario_results.csv"
SUMMARY_PATH = ROOT / "data" / "processed" / "scenario_summary.json"


def load_matched_threshold():
    with open(lp4.METRICS_OUT_PATH) as f:
        m = json.load(f)
    return m["matched_threshold_ratio"], m["matched_threshold_sensitivity"]


def evaluate(plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold, scenario_name, print_prefix=""):
    """Solve one scenario and extract per-plant shortfall-days and cost -
    WITHOUT calling phase4's extract_and_compare (which would overwrite
    Phase 4's shipped output files). Returns per-plant Series plus totals."""
    t0 = time.time()
    prob, x, stock, shortfall, solve_time, status = lp4.build_and_solve(
        plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates
    )
    print(f"{print_prefix}[{scenario_name}] status={status}  solve_time={solve_time:.1f}s")

    rows = []
    for p in plant_id_map.index:
        for d, date_str in enumerate(dates):
            s = stock[(p, d)].value()
            sf = shortfall[(p, d)].value()
            rows.append({"plant_id": p, "date": date_str, "stock": s, "shortfall_tonnes": sf if sf is not None else 0.0})
    traj = pd.DataFrame(rows)
    traj["ratio"] = traj["stock"] / traj["plant_id"].map(safety_floor)
    traj["shortfall_flag"] = traj["ratio"] < threshold
    per_plant_days = traj.groupby("plant_id")["shortfall_flag"].sum()

    dist_lookup = cand.set_index(["plant_id", "mine_id"])["approx_rail_km"].to_dict()
    ship_rows = []
    for (p, m, d), var in x.items():
        qty = var.value()
        if qty is not None and qty > 1e-6:
            ship_rows.append({"plant_id": p, "date": dates[d], "cost_inr": dist_lookup[(p, m)] * lp4.TARIFF_INR_PER_TONNE_KM * qty})
    ship_df = pd.DataFrame(ship_rows)
    cost_per_plant = ship_df.groupby("plant_id")["cost_inr"].sum() if len(ship_df) else pd.Series(dtype=float)
    cost_per_plant = cost_per_plant.reindex(plant_id_map.index).fillna(0.0)
    per_plant_days = per_plant_days.reindex(plant_id_map.index).fillna(0).astype(int)
    cost_per_plant_date = ship_df if len(ship_df) else pd.DataFrame(columns=["plant_id", "date", "cost_inr"])

    return {
        "scenario": scenario_name,
        "status": status,
        "solve_time_sec": solve_time,
        "total_shortfall_days": int(per_plant_days.sum()),
        "total_cost_inr": float(cost_per_plant.sum()),
        "per_plant_days": per_plant_days,
        "cost_per_plant": cost_per_plant,
        "stock_traj": traj,
        "solution_by_plant_date": cost_per_plant_date,
        "wall_time_sec": time.time() - t0,
    }


def build_and_solve_time_varying_capacity(plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor,
                                           dates, outage_mine_id=None, outage_start_day_idx=None):
    """Mirrors phase4_multiperiod_lp.build_and_solve's LP construction
    exactly, but supports ONE mine's capacity dropping to zero starting at
    a specific day index within the SAME solve - phase4's build_and_solve
    only supports a constant capacity per mine for the whole window, which
    can't express "known outage starting on a future day" in a single
    joint solve. Not a phase4 edit - a phase5-local function needed for a
    capability phase4 doesn't have. With outage_mine_id=None this
    reproduces phase4's behaviour exactly (same objective, same
    constraints, same variables)."""
    prob = pulp.LpProblem("coal_multiperiod_min_cost_time_varying", pulp.LpMinimize)
    dist_lookup = cand.set_index(["plant_id", "mine_id"])["approx_rail_km"].to_dict()
    pairs = list(cand[["plant_id", "mine_id"]].itertuples(index=False, name=None))
    plant_ids = list(plant_id_map.index)
    n_days = len(dates)

    x = {(p, m, d): pulp.LpVariable(f"x_{p}_{m}_{d}", lowBound=0) for (p, m) in pairs for d in range(n_days)}
    stock = {(p, d): pulp.LpVariable(f"stock_{p}_{d}") for p in plant_ids for d in range(n_days)}
    shortfall = {(p, d): pulp.LpVariable(f"shortfall_{p}_{d}", lowBound=0) for p in plant_ids for d in range(n_days)}

    transport_cost = pulp.lpSum(dist_lookup[(p, m)] * lp4.TARIFF_INR_PER_TONNE_KM * x[(p, m, d)] for (p, m) in pairs for d in range(n_days))
    shortfall_cost = pulp.lpSum(lp4.SHORTFALL_PENALTY * shortfall[(p, d)] for p in plant_ids for d in range(n_days))
    prob += transport_cost + shortfall_cost

    node_lookup = node_panel.set_index(["plant_id", "date"])
    mines_by_plant = cand.groupby("plant_id")["mine_id"].apply(list).to_dict()
    plants_by_mine = cand.groupby("mine_id")["plant_id"].apply(list).to_dict()

    for p in plant_ids:
        prev_stock = initial_stock[p]
        for d, date_str in enumerate(dates):
            consumption = node_lookup.loc[(p, date_str), "actual_consumption_tonnes"]
            shipped_in = pulp.lpSum(x[(p, m, d)] for m in mines_by_plant.get(p, []))
            prob += stock[(p, d)] == prev_stock + shipped_in - consumption, f"balance_{p}_{d}"
            prob += stock[(p, d)] + shortfall[(p, d)] >= safety_floor[p], f"floor_{p}_{d}"
            prev_stock = stock[(p, d)]

    for m, plants in plants_by_mine.items():
        base_capacity = mine_cap.loc[m, "daily_capacity_tonnes"]
        for d in range(n_days):
            is_outaged = outage_mine_id is not None and m == outage_mine_id and d >= outage_start_day_idx
            capacity = 0.0 if is_outaged else base_capacity
            prob += pulp.lpSum(x[(p, m, d)] for p in plants) <= capacity, f"supply_{m}_{d}"

    t0 = time.time()
    prob.solve(pulp.PULP_CBC_CMD(msg=1, timeLimit=lp4.CBC_TIME_LIMIT_SEC))
    solve_time = time.time() - t0
    status = pulp.LpStatus[prob.status]
    return prob, x, stock, shortfall, solve_time, status


def extract_shortfall(plant_id_map, stock, safety_floor, dates, threshold, scenario_name):
    """Same per-plant-per-day shortfall extraction as evaluate(), factored
    out so it can be reused on a solve produced by
    build_and_solve_time_varying_capacity (which returns the same
    stock/shortfall variable shapes as phase4's build_and_solve)."""
    rows = []
    for p in plant_id_map.index:
        for d, date_str in enumerate(dates):
            s = stock[(p, d)].value()
            rows.append({"plant_id": p, "date": date_str, "stock": s})
    traj = pd.DataFrame(rows)
    traj["ratio"] = traj["stock"] / traj["plant_id"].map(safety_floor)
    traj["shortfall_flag"] = traj["ratio"] < threshold
    per_plant_days = traj.groupby("plant_id")["shortfall_flag"].sum().reindex(plant_id_map.index).fillna(0).astype(int)
    print(f"[{scenario_name}] total shortfall-days: {int(per_plant_days.sum())}")
    return per_plant_days, traj


def sum_costs(x, shortfall, cand, day_indices):
    """Total transport cost and total shortfall tonnes for a solve's
    variables, restricted to a given set of (0-indexed, solve-local) day
    indices. Used both for a solve's full-window totals (all day indices)
    and for a day-scoped subset (e.g. just the outage window within a
    longer solve)."""
    dist_lookup = cand.set_index(["plant_id", "mine_id"])["approx_rail_km"].to_dict()
    day_set = set(day_indices)
    transport_cost = 0.0
    for (p, m, d), var in x.items():
        if d in day_set:
            val = var.value()
            if val is not None and val > 1e-9:
                transport_cost += dist_lookup[(p, m)] * lp4.TARIFF_INR_PER_TONNE_KM * val
    shortfall_tonnes = 0.0
    for (p, d), var in shortfall.items():
        if d in day_set:
            val = var.value()
            if val is not None:
                shortfall_tonnes += val
    return transport_cost, shortfall_tonnes


def run_foresight_test(plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold,
                        target_mine_id, target_mine_name, base_traj, base_solution):
    """Task D, corrected twice now.

    Round 1 fix: both arms use the IDENTICAL outage schedule (mine offline
    days 30-58 only) and differ ONLY in information - ANTICIPATED is a
    single joint 58-day solve with time-varying capacity (known from day
    1); SURPRISE reads days 1-29 from the real Phase 4 base case (no
    truncated re-solve, no end-of-horizon artifact), fixes day-29 stocks,
    then re-solves days 30-58 with the mine offline.

    Round 2 fix: shortfall-DAYS (a threshold-count proxy) is not the LP's
    objective and can move non-monotonically even when advance warning is
    strictly (weakly) beneficial - SURPRISE's day-1-29 decisions are
    feasible for ANTICIPATED's problem too, so ANTICIPATED's objective
    must be <= SURPRISE's by construction (value of information >= 0).
    Report the OBJECTIVE (guaranteed >=0 gap), shortfall TONNES, and
    transport cost directly, with shortfall-days kept only as a labeled
    proxy. Also report a 3-way days-30-58-only cost comparison (base /
    anticipated / surprise) to see whether the outage is cheap in
    shortfall-days but expensive in rupees (re-routing to farther mines).

    base_traj: DataFrame with columns plant_id, date, stock, shortfall_tonnes
               - the base case's full 58-day per-(plant,day) values.
    base_solution: DataFrame with columns plant_id, date, cost_inr - the
               base case's full 58-day per-(plant,day) transport cost."""
    print("=" * 78)
    print(f"D - foresight test (corrected): {target_mine_name} ({target_mine_id}) - the largest-impact B1 outage")
    print("=" * 78)

    half = len(dates) // 2  # 29 -> outage starts at day index 29 (calendar day 30) in both arms
    dates_first, dates_second = dates[:half], dates[half:]
    all_day_idx = list(range(len(dates)))
    second_half_idx_within_anticipated = list(range(half, len(dates)))

    print(f"ANTICIPATED: single joint {len(dates)}-day solve, {target_mine_name} capacity=0 for days {half+1}-{len(dates)} "
          f"only (time-varying), known from day 1...")
    prob_a, x_a, stock_a, shortfall_a, solve_time_a, status_a = build_and_solve_time_varying_capacity(
        plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates,
        outage_mine_id=target_mine_id, outage_start_day_idx=half,
    )
    print(f"  status={status_a}  solve_time={solve_time_a:.1f}s")
    anticipated_objective = prob_a.objective.value()
    anticipated_transport_cost, anticipated_shortfall_tonnes = sum_costs(x_a, shortfall_a, cand, all_day_idx)
    a_days30_58_cost, a_days30_58_tonnes = sum_costs(x_a, shortfall_a, cand, second_half_idx_within_anticipated)
    anticipated_per_plant, _ = extract_shortfall(plant_id_map, stock_a, safety_floor, dates, threshold, "D_anticipated")
    anticipated_total_days = int(anticipated_per_plant.sum())

    print(f"\nSURPRISE part 1: days 1-{half} read directly from the Phase 4 BASE CASE (full 58-day-horizon-aware, "
          f"just didn't know about this future outage - no truncated re-solve, no end-of-horizon artifact)...")
    part1_traj = base_traj[base_traj["date"].isin(dates_first)]
    part1_days = int((part1_traj["stock"] / part1_traj["plant_id"].map(safety_floor) < threshold).sum())
    part1_shortfall_tonnes = float(part1_traj["shortfall_tonnes"].sum())
    part1_transport_cost = float(base_solution[base_solution["date"].isin(dates_first)]["cost_inr"].sum())
    part1_objective = part1_transport_cost + part1_shortfall_tonnes * lp4.SHORTFALL_PENALTY
    print(f"  [D_surprise_part1_from_base] shortfall-days: {part1_days}, shortfall tonnes: {part1_shortfall_tonnes:,.0f}, "
          f"transport cost: Rs {part1_transport_cost:,.0f}")

    last_date = dates_first[-1]
    stock_at_split = base_traj[base_traj["date"] == last_date].set_index("plant_id")["stock"]

    # base case's OWN days-30-58 (mine fully available) - for the 3-way cost comparison
    base_days2_traj = base_traj[base_traj["date"].isin(dates_second)]
    base_days2_shortfall_tonnes = float(base_days2_traj["shortfall_tonnes"].sum())
    base_days2_transport_cost = float(base_solution[base_solution["date"].isin(dates_second)]["cost_inr"].sum())

    mine_cap_out = mine_cap.copy()
    mine_cap_out.loc[target_mine_id, "daily_capacity_tonnes"] = 0.0
    node_panel_second = node_panel[node_panel["date"].isin(dates_second)]

    print(f"SURPRISE part 2: days {half+1}-{len(dates)}, mine offline from day {half+1}, starting from the FIXED "
          f"base-case day-{half} stocks above...")
    prob_s2, x_s2, stock_s2, shortfall_s2, solve_time_s2, status_s2 = lp4.build_and_solve(
        plant_id_map, cand, mine_cap_out, node_panel_second, stock_at_split, safety_floor, dates_second
    )
    print(f"  status={status_s2}  solve_time={solve_time_s2:.1f}s")
    part2_objective = prob_s2.objective.value()
    part2_transport_cost, part2_shortfall_tonnes = sum_costs(x_s2, shortfall_s2, cand, list(range(len(dates_second))))
    part2_per_plant, _ = extract_shortfall(plant_id_map, stock_s2, safety_floor, dates_second, threshold, "D_surprise_part2_outage")
    part2_days = int(part2_per_plant.sum())

    surprise_total_days = part1_days + part2_days
    surprise_total_objective = part1_objective + part2_objective
    surprise_total_transport_cost = part1_transport_cost + part2_transport_cost
    surprise_total_shortfall_tonnes = part1_shortfall_tonnes + part2_shortfall_tonnes

    value_days = surprise_total_days - anticipated_total_days
    value_objective = surprise_total_objective - anticipated_objective
    value_shortfall_tonnes = surprise_total_shortfall_tonnes - anticipated_shortfall_tonnes
    value_transport_cost = surprise_total_transport_cost - anticipated_transport_cost

    print(f"\n  --- FULL 58-DAY TOTALS: ANTICIPATED vs SURPRISE ---")
    print(f"  Objective (Rs, transport+shortfall penalty):  ANTICIPATED {anticipated_objective:,.0f}  vs  SURPRISE {surprise_total_objective:,.0f}")
    print(f"  Shortfall tonnes:                              ANTICIPATED {anticipated_shortfall_tonnes:,.0f}  vs  SURPRISE {surprise_total_shortfall_tonnes:,.0f}")
    print(f"  Transport cost (Rs):                           ANTICIPATED {anticipated_transport_cost:,.0f}  vs  SURPRISE {surprise_total_transport_cost:,.0f}")
    print(f"  Shortfall-DAYS (threshold-count PROXY, not the objective): ANTICIPATED {anticipated_total_days}  vs  SURPRISE {surprise_total_days}")
    print(f"\n  VALUE OF ADVANCE WARNING:")
    print(f"    in OBJECTIVE terms (guaranteed >=0 by construction): Rs {value_objective:+,.0f}")
    print(f"    in shortfall TONNES:                                 {value_shortfall_tonnes:+,.0f} tonnes")
    print(f"    in transport cost:                                   Rs {value_transport_cost:+,.0f}")
    print(f"    in shortfall-DAYS (proxy, can move non-monotonically): {value_days:+d} days\n")

    print(f"  --- DAYS-30-58-ONLY 3-WAY COST COMPARISON (base has the mine available; anticipated/surprise don't) ---")
    print(f"    BASE        (mine available):  transport cost Rs {base_days2_transport_cost:,.0f}, shortfall tonnes {base_days2_shortfall_tonnes:,.0f}")
    print(f"    ANTICIPATED (mine offline, known from day 1): transport cost Rs {a_days30_58_cost:,.0f}, shortfall tonnes {a_days30_58_tonnes:,.0f}")
    print(f"    SURPRISE    (mine offline, no warning):       transport cost Rs {part2_transport_cost:,.0f}, shortfall tonnes {part2_shortfall_tonnes:,.0f}")
    print(f"    Cost of the outage itself (SURPRISE - BASE), days 30-58 only: Rs {part2_transport_cost - base_days2_transport_cost:+,.0f} "
          f"transport cost, {part2_shortfall_tonnes - base_days2_shortfall_tonnes:+,.0f} shortfall tonnes\n")

    return {
        "target_mine_id": target_mine_id, "target_mine_name": target_mine_name,
        "anticipated_total_shortfall_days": anticipated_total_days,
        "surprise_total_shortfall_days": surprise_total_days,
        "surprise_part1_days": part1_days,
        "surprise_part2_days": part2_days,
        "value_of_warning_shortfall_days": value_days,
        "anticipated_objective_inr": anticipated_objective,
        "surprise_objective_inr": surprise_total_objective,
        "value_of_warning_objective_inr": value_objective,
        "anticipated_shortfall_tonnes": anticipated_shortfall_tonnes,
        "surprise_shortfall_tonnes": surprise_total_shortfall_tonnes,
        "value_of_warning_shortfall_tonnes": value_shortfall_tonnes,
        "anticipated_transport_cost_inr": anticipated_transport_cost,
        "surprise_transport_cost_inr": surprise_total_transport_cost,
        "value_of_warning_transport_cost_inr": value_transport_cost,
        "days30_58_comparison": {
            "base_transport_cost_inr": base_days2_transport_cost,
            "base_shortfall_tonnes": base_days2_shortfall_tonnes,
            "anticipated_transport_cost_inr": a_days30_58_cost,
            "anticipated_shortfall_tonnes": a_days30_58_tonnes,
            "surprise_transport_cost_inr": part2_transport_cost,
            "surprise_shortfall_tonnes": part2_shortfall_tonnes,
            "outage_cost_transport_inr": part2_transport_cost - base_days2_transport_cost,
            "outage_cost_shortfall_tonnes": part2_shortfall_tonnes - base_days2_shortfall_tonnes,
        },
        "note": "corrected version (round 2) - both arms share the identical outage schedule (offline days 30-58 "
                "only); part 1 of SURPRISE is read from the full-horizon Phase 4 base case, not a truncated 29-day "
                "re-solve; value of warning is now reported in objective/tonnes/cost terms (guaranteed >=0 for the "
                "objective by construction), with shortfall-days kept only as a labeled threshold-count proxy that "
                "can move non-monotonically.",
    }


def main():
    print("=" * 78)
    print("Phase 5 Step A - loading Phase 4 base inputs (imported, not rebuilt)")
    print("=" * 78)
    plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates = lp4.build_multiperiod_inputs()
    threshold, sensitivity = load_matched_threshold()
    print(f"Using Phase 4's shipped matched threshold={threshold}, sensitivity={sensitivity} (not re-derived)\n")

    # needed later for Task C's state aggregation
    panel = pd.read_csv(lp3.PANEL_PATH)
    mapping = pd.read_csv(lp3.MAPPING_PATH)
    confirmed = mapping[mapping["confirmed_wri_name"].notna() & (mapping["confirmed_wri_name"].str.strip() != "")][["cea_name", "confirmed_wri_name"]]
    nodes = pd.read_csv(lp3.NODES_PATH)
    matched = confirmed[confirmed["cea_name"].isin(panel["plant_name"])]
    raw_map = matched.merge(nodes[["plant_id", "name"]], left_on="confirmed_wri_name", right_on="name", how="inner")
    constituents = raw_map.groupby("plant_id")["cea_name"].apply(list)

    all_results = {}
    all_rows = []

    # --- Base case verification ---
    print("=" * 78)
    print("Verifying: base case through this framework must match Phase 4 exactly")
    print("=" * 78)
    base = evaluate(plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold, "BASE")
    with open(lp4.METRICS_OUT_PATH) as f:
        phase4_metrics = json.load(f)
    expected_days = phase4_metrics["sim_shortfall_plant_days_matched"]
    expected_cost = phase4_metrics["total_transport_cost_inr"]
    days_diff = abs(base["total_shortfall_days"] - expected_days)
    cost_diff_pct = abs(base["total_cost_inr"] - expected_cost) / expected_cost * 100
    print(f"  Phase 4 shipped: {expected_days} shortfall-days, Rs {expected_cost:,.0f} cost")
    print(f"  This framework:  {base['total_shortfall_days']} shortfall-days, Rs {base['total_cost_inr']:,.0f} cost")
    print(f"  Difference: {days_diff} days, {cost_diff_pct:.3f}% cost")
    if days_diff > 2 or cost_diff_pct > 0.5:
        raise SystemExit(
            f"STOP: base case does NOT reproduce Phase 4's numbers within tolerance "
            f"({days_diff} days / {cost_diff_pct:.2f}% cost off) - the framework changed something. "
            f"Report this before running any scenario."
        )
    print("  MATCH confirmed (within tolerance) - proceeding to scenarios.\n")
    all_results["base"] = base
    for pid, days in base["per_plant_days"].items():
        all_rows.append({"scenario": "base", "plant_id": pid, "plant_name": plant_id_map.loc[pid, "cea_name"],
                          "shortfall_days": days, "cost_inr": base["cost_per_plant"][pid],
                          "delta_shortfall_days": 0, "delta_cost_inr": 0.0})

    def record(name, result):
        all_results[name] = result
        for pid, days in result["per_plant_days"].items():
            all_rows.append({
                "scenario": name, "plant_id": pid, "plant_name": plant_id_map.loc[pid, "cea_name"],
                "shortfall_days": days, "cost_inr": result["cost_per_plant"][pid],
                "delta_shortfall_days": int(days - base["per_plant_days"][pid]),
                "delta_cost_inr": float(result["cost_per_plant"][pid] - base["cost_per_plant"][pid]),
            })

    # --- B1: single-mine outages, top 5 by shipped tonnage ---
    print("=" * 78)
    print("B1 - single-mine outages (top 5 mines by tonnage shipped in Phase 4's solution)")
    print("=" * 78)
    lp4_solution = pd.read_csv(lp4.SOLUTION_OUT_PATH)
    top5_mines = lp4_solution.groupby(["mine_id", "mine_name"])["tonnes"].sum().sort_values(ascending=False).head(5)
    print("Top 5 mines:")
    for (mid, mname), tonnes in top5_mines.items():
        print(f"    {mid}  {mname:45s}  {tonnes:,.0f} t shipped over 58 days")
    print()

    b1_results = {}
    for (mid, mname), _ in top5_mines.items():
        mine_cap_out = mine_cap.copy()
        mine_cap_out.loc[mid, "daily_capacity_tonnes"] = 0.0
        name = f"B1_outage_{mid}"
        res = evaluate(plant_id_map, cand, mine_cap_out, node_panel, initial_stock, safety_floor, dates, threshold, name)
        record(name, res)
        b1_results[mid] = res
        broken = res["per_plant_days"][res["per_plant_days"] > base["per_plant_days"]]
        broken = broken[(res["per_plant_days"] - base["per_plant_days"]) > 0].sort_values(ascending=False)
        print(f"    {mname}: total shortfall-days {res['total_shortfall_days']} (base {base['total_shortfall_days']}, "
              f"+{res['total_shortfall_days']-base['total_shortfall_days']}). Plants affected: {len(broken)}")
        for pid in broken.head(5).index:
            delta = res["per_plant_days"][pid] - base["per_plant_days"][pid]
            print(f"        {plant_id_map.loc[pid,'cea_name']:40s} +{delta} days (base {base['per_plant_days'][pid]} -> {res['per_plant_days'][pid]})")
    print()

    # --- B2: fleet-wide capacity cut (monsoon proxy) ---
    print("=" * 78)
    print("B2 - fleet-wide mine capacity cut (monsoon proxy): 10/20/30/40%")
    print("=" * 78)
    b2_results = {}
    for x_pct in [10, 20, 30, 40]:
        mine_cap_cut = mine_cap.copy()
        mine_cap_cut["daily_capacity_tonnes"] *= (1 - x_pct / 100.0)
        name = f"B2_capacity_cut_{x_pct}pct"
        res = evaluate(plant_id_map, cand, mine_cap_cut, node_panel, initial_stock, safety_floor, dates, threshold, name)
        record(name, res)
        b2_results[x_pct] = res
        print(f"    -{x_pct}% capacity: total shortfall-days {res['total_shortfall_days']} "
              f"(+{res['total_shortfall_days']-base['total_shortfall_days']} vs base), "
              f"cost Rs {res['total_cost_inr']/1e7:,.1f} crore")
    print()

    # --- B3: demand surge (heatwave proxy) ---
    print("=" * 78)
    print("B3 - fleet-wide demand surge (heatwave proxy): +10/+20%")
    print("=" * 78)
    b3_results = {}
    for y_pct in [10, 20]:
        node_panel_surge = node_panel.copy()
        node_panel_surge["actual_consumption_tonnes"] *= (1 + y_pct / 100.0)
        name = f"B3_demand_surge_{y_pct}pct"
        res = evaluate(plant_id_map, cand, mine_cap, node_panel_surge, initial_stock, safety_floor, dates, threshold, name)
        record(name, res)
        b3_results[y_pct] = res
        print(f"    +{y_pct}% demand: total shortfall-days {res['total_shortfall_days']} "
              f"(+{res['total_shortfall_days']-base['total_shortfall_days']} vs base), "
              f"cost Rs {res['total_cost_inr']/1e7:,.1f} crore")
    print()

    # --- B4: long-haul restriction ---
    print("=" * 78)
    print("B4 - long-haul restriction: cap candidate mines at D km")
    print("=" * 78)
    b4_results = {}
    for d_km in [500, 800]:
        cand_capped = cand[cand["approx_rail_km"] <= d_km].copy()
        name = f"B4_distance_cap_{d_km}km"
        res = evaluate(plant_id_map, cand_capped, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold, name)
        record(name, res)
        b4_results[d_km] = res
        print(f"    D={d_km} km: {len(cand_capped)}/{len(cand)} candidate pairs kept. "
              f"Total shortfall-days {res['total_shortfall_days']} (+{res['total_shortfall_days']-base['total_shortfall_days']} vs base)")
        rj_plants = ["SURATGARH", "TALWANDI SABO", "GOINDWAL SAHIB", "RAJIV GANDHI", "MAHATMA GANDHI", "INDIRA GANDHI"]
        for pid in plant_id_map.index:
            name_up = plant_id_map.loc[pid, "cea_name"].upper()
            if any(k in name_up for k in rj_plants):
                d = res["per_plant_days"][pid]
                print(f"        {plant_id_map.loc[pid,'cea_name']:40s} {d}/58 shortfall-days at D={d_km}km (base {base['per_plant_days'][pid]})")
    print()

    # --- C: fragility ranking across B1-B4 (13 scenarios; excludes base and D's sub-solves) ---
    # TWO rankings, not one: a plant already broken in the base case (e.g.
    # Bellary/Kudgi/Tuticorin, which are Phase 4's own matched-threshold
    # "worse" plants) will trivially "break" in every scenario too - that's
    # pre-existing failure carrying forward, not shock-induced fragility.
    # The DELTA ranking (broke in a scenario but NOT in the base case) is
    # the one a planner should actually act on.
    print("=" * 78)
    print("C - fragility ranking: how many of the 13 B1-B4 scenarios does each plant BREAK in?")
    print('    ("breaks" = matched-threshold shortfall on >=25% of the 58 days, i.e. >=15 days)')
    print("=" * 78)
    scenario_names = [n for n in all_results if n != "base"]
    base_broke = base["per_plant_days"] >= (0.25 * len(dates))

    total_count = pd.Series(0, index=plant_id_map.index)
    shock_count = pd.Series(0, index=plant_id_map.index)
    for name in scenario_names:
        broke = all_results[name]["per_plant_days"] >= (0.25 * len(dates))
        total_count += broke.astype(int)
        shock_count += (broke & ~base_broke).astype(int)

    fragility = pd.DataFrame({
        "plant_name": plant_id_map.loc[total_count.index, "cea_name"],
        "base_case_broken": base_broke,
        "total_broken_in": total_count,
        "shock_induced_broken_in": shock_count,
        "n_scenarios_total": len(scenario_names),
    })

    print(f"\n--- RANKING 1: total broken-in count (base case + all scenarios) - relabeled, NOT a fragility discovery ---")
    total_top = fragility.sort_values("total_broken_in", ascending=False)
    for _, row in total_top.head(15).iterrows():
        tag = " [ALREADY BROKEN IN BASE CASE]" if row["base_case_broken"] else ""
        print(f"    {row['plant_name']:40s} broke in {row['total_broken_in']}/{row['n_scenarios_total']} scenarios{tag}")

    print(f"\n--- RANKING 2: shock-induced fragility (broke in scenario, did NOT break in base case) - the real signal ---")
    shock_top = fragility.sort_values("shock_induced_broken_in", ascending=False)
    for _, row in shock_top.head(15).iterrows():
        print(f"    {row['plant_name']:40s} broke in {row['shock_induced_broken_in']}/{row['n_scenarios_total']} scenarios it wasn't already broken in")

    phase4_worse = {"BELLARY TPS", "TUTICORIN TPS", "KUDGI STPP", "NTPL TUTICORIN  TPP", "PARAS TPS", "AMRAVATI TPS"}
    total_top15_names = set(total_top.head(15)["plant_name"])
    overlap = phase4_worse & total_top15_names
    print(f"\nPhase 4's 6 matched-threshold 'worse' plants also in the TOTAL-BROKEN-IN top-15: {len(overlap)}/6 -> {sorted(overlap)}")
    print("  (Expected and not independent corroboration: Phase 5 IMPORTS Phase 4's model, so a plant already")
    print("   broken in Phase 4's base case is mechanically still broken here - this is internal consistency,")
    print("   not a second, independent analysis agreeing. Independent corroboration is Phase 3's single-period")
    print("   model separately flagging the Rajasthan/Punjab long-haul plants B4 reproduces below.)\n")

    # state aggregation - use the SHOCK-INDUCED count (the real fragility signal)
    panel_states = panel[["plant_name", "state"]].drop_duplicates("plant_name").set_index("plant_name")["state"]
    frag_by_state_rows = []
    for pid, names in constituents.items():
        if pid not in fragility.index:
            continue
        st = panel_states.get(names[0], "Unknown")
        frag_by_state_rows.append({"plant_id": pid, "state": st, "shock_induced_broken_in": shock_count[pid]})
    frag_state_df = pd.DataFrame(frag_by_state_rows)
    frag_by_state = frag_state_df.groupby("state")["shock_induced_broken_in"].agg(["sum", "mean", "count"]).sort_values("sum", ascending=False)
    print("Shock-induced fragility aggregated by state (sum across all plants in that state):")
    print(frag_by_state.head(10).to_string())
    print()

    # --- D: foresight test on the largest-impact B1 outage ---
    b1_deltas = {mid: all_results[f"B1_outage_{mid}"]["total_shortfall_days"] - base["total_shortfall_days"] for mid, _ in top5_mines.index}
    target_mid = max(b1_deltas, key=b1_deltas.get)
    target_mname = [mname for (mid, mname) in top5_mines.index if mid == target_mid][0]
    print(f"Largest-impact B1 outage: {target_mname} ({target_mid}), +{b1_deltas[target_mid]} shortfall-days\n")
    foresight = run_foresight_test(
        plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold,
        target_mid, target_mname, base["stock_traj"], base["solution_by_plant_date"]
    )

    # --- save results table + summary ---
    results_df = pd.DataFrame(all_rows)
    results_df.to_csv(RESULTS_PATH, index=False)
    print(f"Wrote {RESULTS_PATH}: {len(results_df)} rows")

    summary = {
        "matched_threshold": threshold,
        "matched_threshold_sensitivity": sensitivity,
        "base_case_verification": {
            "phase4_shortfall_days": int(expected_days), "framework_shortfall_days": int(base["total_shortfall_days"]),
            "phase4_cost_inr": expected_cost, "framework_cost_inr": base["total_cost_inr"],
        },
        "scenarios": {
            name: {
                "status": r["status"], "solve_time_sec": r["solve_time_sec"],
                "total_shortfall_days_raw": r["total_shortfall_days"],
                "total_shortfall_days_sensitivity_adjusted": round(r["total_shortfall_days"] / sensitivity, 1),
                "total_cost_inr": r["total_cost_inr"],
                "delta_shortfall_days_vs_base": r["total_shortfall_days"] - base["total_shortfall_days"],
                "delta_cost_inr_vs_base": r["total_cost_inr"] - base["total_cost_inr"],
            }
            for name, r in all_results.items()
        },
        "fragility_total_broken_in_top15": total_top.head(15).to_dict(orient="records"),
        "fragility_shock_induced_top15": shock_top.head(15).to_dict(orient="records"),
        "fragility_phase4_worse_overlap": {
            "overlap_count": len(overlap), "overlap_plants": sorted(overlap),
            "note": "expected internal consistency (Phase 5 imports Phase 4's model) - not independent corroboration",
        },
        "fragility_by_state_top10_shock_induced": frag_by_state.head(10).reset_index().to_dict(orient="records"),
        "foresight_test": {
            "target_mine_id": foresight["target_mine_id"], "target_mine_name": foresight["target_mine_name"],
            "anticipated_total_shortfall_days": foresight["anticipated_total_shortfall_days"],
            "surprise_total_shortfall_days": foresight["surprise_total_shortfall_days"],
            "surprise_part1_days_no_outage": foresight["surprise_part1_days"],
            "surprise_part2_days_with_outage": foresight["surprise_part2_days"],
            "value_of_advance_warning_shortfall_days_PROXY": foresight["value_of_warning_shortfall_days"],
            "anticipated_objective_inr": foresight["anticipated_objective_inr"],
            "surprise_objective_inr": foresight["surprise_objective_inr"],
            "value_of_advance_warning_objective_inr": foresight["value_of_warning_objective_inr"],
            "anticipated_shortfall_tonnes": foresight["anticipated_shortfall_tonnes"],
            "surprise_shortfall_tonnes": foresight["surprise_shortfall_tonnes"],
            "value_of_advance_warning_shortfall_tonnes": foresight["value_of_warning_shortfall_tonnes"],
            "anticipated_transport_cost_inr": foresight["anticipated_transport_cost_inr"],
            "surprise_transport_cost_inr": foresight["surprise_transport_cost_inr"],
            "value_of_advance_warning_transport_cost_inr": foresight["value_of_warning_transport_cost_inr"],
            "days30_58_comparison": foresight["days30_58_comparison"],
            "note": foresight["note"],
        },
    }
    with open(SUMMARY_PATH, "w") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"Wrote {SUMMARY_PATH}")

    return plant_id_map, cand, mine_cap, node_panel, initial_stock, safety_floor, dates, threshold, base, top5_mines, all_results, results_df


if __name__ == "__main__":
    main()
