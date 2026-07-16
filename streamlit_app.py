"""Overview page - Streamlit Cloud entry point. Read-only presentation
layer over data/processed/*.json|csv - see app_utils.py docstring."""

import streamlit as st
import app_utils as au

st.set_page_config(page_title="Rail-Linked Coal Supply Optimization", page_icon="🚂", layout="wide")

GITHUB_URL = "https://github.com/amanahma/Coal_Optimization"  # TODO: set before deploying

st.title("🚂 Rail-Linked Coal Supply Optimization")
st.markdown(
    "**Could better rail routing have kept India's coal-fired power plants above "
    "crisis-level stock over a real 58-day window?** This app is a read-only "
    "presentation of a multi-period transportation LP built on CEA's own daily "
    "coal-stock reports, stress-tested against mine outages, capacity cuts, and "
    "demand surges."
)
st.caption(f"Full source, phase-by-phase notebooks, and math formulation: [GitHub repository]({GITHUB_URL})")

st.divider()
st.header("Headline results")
st.caption(
    "Every number below is read live from `data/processed/*.json` — nothing on this "
    "page is computed by the app. Each result's caveat is shown next to it, not "
    "hidden in a footnote."
)

lp_vs_baseline = au.load_lp_vs_baseline()
phase4 = au.load_phase4_metrics()
scenario_summary = au.load_scenario_summary()

col1, col2 = st.columns(2)

with col1:
    st.subheader("1 — The naive baseline was never achievable")
    baseline_cr = lp_vs_baseline["baseline_avg_daily_cost_inr_crore"]
    lp_cr = lp_vs_baseline["lp_total_cost_inr_crore_per_day"]
    pct = lp_vs_baseline["pct_change_lp_vs_baseline"]
    st.metric("Naive nearest-mine baseline", f"₹{baseline_cr:,.2f} crore/day")
    st.metric("Capacity-constrained optimum (Phase 3)", f"₹{lp_cr:,.2f} crore/day", delta=f"+{pct:.0f}% vs. baseline")
    st.caption(
        "The baseline ignores mine capacity entirely, assuming every plant can draw "
        "unlimited coal from its nearest mine. **This is not the optimizer making "
        "things worse — it's the honest price of a constraint the baseline pretended "
        "didn't exist.**"
    )
    au.caveat_tariff()

with col2:
    st.subheader("2 — Optimized routing vs. real history")
    real_days = phase4["real_critical_plant_days"]
    matched_days = phase4["sim_shortfall_plant_days_matched"]
    adj_days = phase4["sim_shortfall_plant_days_matched_sensitivity_adjusted"]
    raw_pct = 100 * (matched_days - real_days) / real_days
    adj_pct = 100 * (adj_days - real_days) / real_days
    st.metric("Real historical critical plant-days", f"{real_days}")
    st.metric(
        "Optimized model, matched threshold",
        f"{matched_days}",
        delta=f"{raw_pct:.1f}% ({matched_days} vs {real_days})",
        delta_color="inverse",
    )
    st.caption(f"Sensitivity-adjusted for a known threshold gap: **~{adj_days:.0f} vs {real_days} ({adj_pct:.1f}%)**. Report both.")
    au.caveat_foresight()

st.divider()
col3, col4 = st.columns(2)

with col3:
    st.subheader("3 — A mine outage costs money, not stockouts")
    d3058 = scenario_summary["foresight_test"]["days30_58_comparison"]
    outage_cost_cr = d3058["outage_cost_transport_inr"] / 1e7
    st.metric("Cost of one major mine offline for 29 days", f"₹{outage_cost_cr:.2f} crore")
    st.caption(
        "Delivered tonnage is essentially unchanged (rerouted to farther mines) — "
        "the damage is almost entirely a transport-cost story. Advance warning of "
        "this specific outage had **no measurable value**: the computed 'value of "
        "warning' was ~1.5×10⁻⁸ of the objective, indistinguishable from solver "
        "noise, not a real economic saving."
    )

with col4:
    st.subheader("4 — The fleet's breaking point")
    curve = au.b2_capacity_cut_curve()
    bp = au.find_breaking_point(curve)
    if bp:
        low, high, jump = bp
        base_days = curve["shortfall_days"].iloc[0]
        st.metric(f"Shortfall-day jump, {low}%→{high}% capacity cut", f"+{jump} days")
        st.caption(
            f"Shortfall rises roughly linearly through the lower cut levels, then "
            f"**jumps sharply between a {low}% and {high}% mine-capacity cut** (a "
            f"monsoon-disruption proxy) — the system has real but limited slack, "
            f"and runs out abruptly, not gradually. See the Scenarios page for the "
            f"full curve."
        )
    au.caveat_illustrative_scenarios()

st.divider()
st.header("The optimized fleet vs. real history")
st.image(str(au.ROOT / "docs" / "hero_chart.png"), width="stretch")
st.caption(
    "Plants below crisis-level stock, day by day. The optimized model (red) stays "
    "flat and low while real history (blue) climbs through the second half of the "
    "window — see the Model Results page to explore this per-plant, and to see how "
    "this comparison shifts under a different shortfall threshold."
)

st.divider()
au.caveat_scope()
st.caption(
    "Pages: **Overview** (this page) · **Network Map** (plants, mines, and Phase 3's "
    "chosen routes) · **Model Results** (per-plant trajectories, threshold and tariff "
    "sliders) · **Scenarios** (stress tests and fragility rankings) · **Method & "
    "Caveats** (phase-by-phase method, validation history, full limitations list)."
)
