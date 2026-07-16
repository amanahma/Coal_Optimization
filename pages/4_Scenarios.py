"""Scenarios - the 13 Phase 5 stress tests, the capacity-cut breaking
point, both fragility rankings, and the foresight-test result."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import app_utils as au

st.set_page_config(page_title="Scenarios", page_icon="⚡", layout="wide")
st.title("⚡ Scenario analysis")

au.caveat_foresight()
au.caveat_illustrative_scenarios()
au.caveat_scope()

summary = au.load_scenario_summary()

st.header("All 13 scenarios vs. base case")
rows = []
for name, r in summary["scenarios"].items():
    rows.append({
        "scenario": name,
        "shortfall days (raw)": r["total_shortfall_days_raw"],
        "shortfall days (sensitivity-adj.)": r["total_shortfall_days_sensitivity_adjusted"],
        "Δ shortfall days vs base": r["delta_shortfall_days_vs_base"],
        "cost (₹ crore)": round(r["total_cost_inr"] / 1e7, 1),
        "Δ cost vs base (₹ crore)": round(r["delta_cost_inr_vs_base"] / 1e7, 1),
        "status": r["status"],
    })
scen_df = pd.DataFrame(rows).sort_values("Δ shortfall days vs base", ascending=False)
st.dataframe(scen_df, width="stretch", hide_index=True)
st.caption(
    "Cost *falling* under B2 (capacity cut) and B4 (distance cap) scenarios is not a "
    "saving — it's undelivered coal. Less capacity or a tighter distance cap means "
    "less tonnage physically CAN move, so transport cost drops mechanically while "
    "shortfall absorbs the difference."
)

st.divider()

st.header("Breaking point: fleet-wide mine-capacity cut (monsoon proxy)")
curve = au.b2_capacity_cut_curve()
bp = au.find_breaking_point(curve)

fig = go.Figure()
fig.add_trace(go.Scatter(x=curve["cut_pct"], y=curve["shortfall_days"], mode="lines+markers",
                          line=dict(color="#e34948", width=2.5), marker=dict(size=9)))
fig.update_layout(
    height=380, margin=dict(t=20, l=10, r=10, b=10),
    xaxis_title="capacity cut (%)", yaxis_title="total shortfall plant-days (of 5,916)",
    plot_bgcolor="#fcfcfb", paper_bgcolor="#fcfcfb",
)
st.plotly_chart(fig, use_container_width=True)
if bp:
    low, high, jump = bp
    st.caption(
        f"Shortfall rises roughly linearly through the lower cut levels, then jumps by "
        f"**+{jump} shortfall-days between {low}% and {high}%** — several times larger "
        f"than any other step. That's the fleet's effective breaking point: it has real "
        f"but limited slack, and runs out abruptly, not gradually."
    )
st.caption(
    "Constant daily mine capacity (annual production ÷ 365) makes this a crude, "
    "flat-percentage proxy for what's actually a seasonal, regionally uneven monsoon "
    "disruption — see Method & Caveats."
)

st.divider()

st.header("Fragility ranking — two different rankings, not one")
st.markdown(
    "A plant already broken in the base case will trivially \"break\" in nearly every "
    "scenario too, since it never recovers — that's pre-existing failure, not "
    "shock-induced fragility. Both rankings are shown so this distinction can't be missed."
)

col1, col2 = st.columns(2)
with col1:
    st.subheader("Total broken-in count")
    st.caption("⚠️ **NOT a fragility discovery** — dominated by plants already broken at baseline.")
    total_df = pd.DataFrame(summary["fragility_total_broken_in_top15"])
    st.dataframe(
        total_df[["plant_name", "total_broken_in", "n_scenarios_total", "base_case_broken"]],
        width="stretch", hide_index=True,
    )
with col2:
    st.subheader("Shock-induced fragility")
    st.caption("✅ **The actionable ranking** — fine at baseline, broken under stress.")
    shock_df = pd.DataFrame(summary["fragility_shock_induced_top15"])
    st.dataframe(
        shock_df[["plant_name", "shock_induced_broken_in", "n_scenarios_total"]],
        width="stretch", hide_index=True,
    )
st.caption(
    "These are almost entirely different plants — most of the total-broken-in top-15 "
    "contribute *zero* shock-induced breaks, because they were already broken before "
    "any scenario was applied."
)

st.divider()

st.header("The foresight test: value of advance warning")
ft = summary["foresight_test"]
d3058 = ft["days30_58_comparison"]

c1, c2, c3 = st.columns(3)
c1.metric("Outage cost (days 30-58, transport only)", f"₹{d3058['outage_cost_transport_inr']/1e7:.2f} crore")
c2.metric("Value of advance warning (objective)", f"₹{ft['value_of_advance_warning_objective_inr']:,.0f}")
c3.metric("...as a share of the objective", "~1.5×10⁻⁸ (solver noise)")

st.warning(
    f"**The ₹{ft['value_of_advance_warning_objective_inr']:,.0f} 'value of warning' figure is "
    f"not a reliable economic result** — it's a relative difference of ~1.57×10⁻⁸ against a "
    f"₹12.8 trillion objective, far below CBC's own solver tolerance. Only its *sign* is "
    f"guaranteed correct (value of information can't be negative). The honest conclusion: "
    f"**advance warning has no measurable value for {ft['target_mine_name']} specifically**, "
    f"distinct from the real, ~₹{d3058['outage_cost_transport_inr']/1e7:.2f} crore cost of the "
    f"outage itself, which does not depend on warning at all."
)
st.caption(
    f"Target mine: {ft['target_mine_name']}. ANTICIPATED (offline days 30-58, known from day 1) vs. "
    f"SURPRISE (identical outage, no advance notice) — both variants share the exact same outage "
    f"schedule, differing only in information. See Method & Caveats for the full derivation and "
    f"the two rounds of correction this result went through."
)
