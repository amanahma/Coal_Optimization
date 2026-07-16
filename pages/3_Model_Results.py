"""Model Results - per-plant trajectories, a live shortfall-threshold
slider, and a live tariff slider. Both sliders only RECOUNT/RESCALE
already-computed columns - no LP is solved here."""

import plotly.graph_objects as go
import streamlit as st

import app_utils as au

st.set_page_config(page_title="Model Results", page_icon="📊", layout="wide")
st.title("📊 Model results")

au.caveat_foresight()
au.caveat_scope()

traj = au.load_trajectories()

# --------------------------------------------------------------------------
# Per-plant trajectory
# --------------------------------------------------------------------------
st.header("Simulated vs. real stock, one plant at a time")

plant_names = sorted(traj["plant_name"].unique())
default_idx = plant_names.index("MAHAN TPP") if "MAHAN TPP" in plant_names else 0
selected_plant = st.selectbox("Plant", plant_names, index=default_idx)

p_traj = traj[traj["plant_name"] == selected_plant].sort_values("date")

fig = go.Figure()
fig.add_trace(go.Scatter(x=p_traj["date"], y=p_traj["real_stock_tonnes"], name="Real stock", line=dict(color="#2a78d6", width=2)))
fig.add_trace(go.Scatter(x=p_traj["date"], y=p_traj["simulated_stock_tonnes"], name="Simulated stock (optimized)", line=dict(color="#e34948", width=2)))
fig.add_trace(go.Scatter(
    x=p_traj["date"], y=p_traj["safety_floor_tonnes"], name="Safety floor (normative)",
    line=dict(color="#898781", width=1.5, dash="dot"),
))
fig.update_layout(
    template="plotly_white",
    height=430, margin=dict(t=30, l=10, r=10, b=10),
    yaxis_title="tonnes", legend=dict(orientation="h", yanchor="bottom", y=1.02),
)
st.plotly_chart(fig, use_container_width=True)
st.caption(
    "Simulated stock can go below zero as a bookkeeping convention (see "
    "`docs/formulation.md`) — it represents shortfall beyond the safety floor, "
    "not a literal negative physical stockpile."
)

st.divider()

# --------------------------------------------------------------------------
# Threshold slider - the sensitivity caveat, made interactive
# --------------------------------------------------------------------------
st.header("Threshold slider: how the '266 vs 472' headline depends on where you draw the line")

st.markdown(
    "The model's shortfall flag fires when simulated stock falls below **threshold × "
    "safety floor**. The shipped comparison uses **0.25** — derived from CEA's own "
    "published stock-adequacy percentage, and it independently reproduces CEA's "
    "**official rule: critical = actual stock < 25% of normative**. An earlier, "
    "purely data-driven sweep (maximizing agreement with real crisis labels) landed "
    "on **0.245** — nearly the same number, from a different derivation. Move the "
    "slider to see how sensitive the headline is to this choice."
)

threshold = st.slider(
    "Shortfall threshold (× safety floor)", min_value=0.05, max_value=0.80, value=au.MATCHED_THRESHOLD_SHIPPED, step=0.005,
    help="0.25 = shipped value (CEA-published-pct calibrated). 0.245 = Youden's-J-derived value from the pipeline's own recomputed ratio.",
)

result = au.shortfall_days_at_threshold(threshold)
c1, c2, c3 = st.columns(3)
c1.metric("Real critical plant-days", result["real_days"])
c2.metric(f"Model shortfall plant-days @ {threshold:.3f}", result["matched_days"])
c3.metric("Change vs. real", f"{result['pct_change']:+.1f}%")

curve = au.threshold_sensitivity_curve()
fig2 = go.Figure()
fig2.add_trace(go.Scatter(x=curve["threshold"], y=curve["matched_days"], name="Model shortfall-days", line=dict(color="#e34948", width=2)))
fig2.add_hline(y=result["real_days"], line_dash="dash", line_color="#2a78d6", annotation_text="Real (472)")
# 0.25 and 0.245 sit only 0.005 apart on the x-axis - their annotations would
# collide if placed at the same height, so they're staggered vertically.
fig2.add_vline(x=0.25, line_dash="dot", line_color="#898781", annotation_text="0.25 (shipped)",
                annotation_position="top", annotation_yshift=16)
fig2.add_vline(x=0.245, line_dash="dot", line_color="#c3c2b7", annotation_text="0.245 (Youden)",
                annotation_position="top", annotation_yshift=-4)
fig2.add_vline(x=threshold, line_color="#0b0b0b", annotation_text="current", annotation_position="bottom")
fig2.update_layout(
    template="plotly_white",
    height=380, margin=dict(t=55, l=10, r=10, b=10),
    xaxis_title="threshold (× safety floor)", yaxis_title="shortfall plant-days (of 5,916)",
)
st.plotly_chart(fig2, use_container_width=True)
st.caption(
    "This slider **is** the Phase 4 sensitivity caveat, made visible: the headline "
    "comparison is not a fixed fact, it depends on a threshold choice that was "
    "calibrated on a related-but-different scale from what it's applied to. See "
    "Method & Caveats for the full explanation."
)

st.divider()

# --------------------------------------------------------------------------
# Tariff slider - live rescaling, no re-solve
# --------------------------------------------------------------------------
st.header("Tariff slider: rescaling Phase 3's baseline-vs-optimum comparison")

baseline = au.load_baseline_metrics()
lp_vs_baseline = au.load_lp_vs_baseline()

baseline_dt = baseline["baseline_total_transport_cost_inr"] / baseline["tariff_inr_per_tonne_km"]
lp_dt_per_day = lp_vs_baseline["lp_total_cost_inr_per_day"] / lp_vs_baseline["tariff_inr_per_tonne_km"]

tariff = st.slider("Tariff (₹/tonne-km)", min_value=0.5, max_value=5.0, value=au.TARIFF_DEFAULT, step=0.1)
au.caveat_tariff(tariff)

new_baseline_58day_cr = baseline_dt * tariff / 1e7
new_lp_per_day_cr = lp_dt_per_day * tariff / 1e7
new_baseline_per_day_cr = new_baseline_58day_cr / 58

c4, c5 = st.columns(2)
c4.metric("Naive baseline (per day)", f"₹{new_baseline_per_day_cr:,.2f} crore")
c5.metric("Capacity-constrained optimum (per day)", f"₹{new_lp_per_day_cr:,.2f} crore",
          delta=f"{100*(new_lp_per_day_cr-new_baseline_per_day_cr)/new_baseline_per_day_cr:+.1f}%")
st.caption(
    "Cost = distance × tonnes × tariff, so every rupee figure scales linearly with "
    "the tariff — this is a pure rescaling of the distance×tonnes totals already "
    "computed in Phase 2/3, not a re-solve. The underlying routes and tonnages "
    "never change."
)
