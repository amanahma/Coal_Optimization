"""Network Map - plants, mines, and Phase 3's chosen single-day routes."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import app_utils as au

st.set_page_config(page_title="Network Map", page_icon="🗺️", layout="wide")
st.title("🗺️ The network: plants, mines, and Phase 3's chosen routes")

st.info(
    "This map shows **Phase 3's single-period LP** (441 shipments, one representative "
    "day) — not the 58-day Phase 4/5 models, which have too many shipments (22,721) "
    "to render usefully on a map. Routes reflect the placeholder ₹1.5/tonne-km tariff "
    "and straight-line×1.35 distance approximation; see Method & Caveats."
)
au.caveat_scope()

shipments, n_failed = au.build_shipments_with_coords()

st.caption(
    f"**Join note**: `lp_solution.csv` contains synthetic mine IDs (`XM<hash>`) created "
    f"during Phase 3's candidate-list widening — these don't exist in the mines Excel "
    f"file, so this map joins on **mine name**, not mine ID. "
    f"{'All ' + str(len(shipments)) + ' shipments joined successfully.' if n_failed == 0 else f'{n_failed} of {len(shipments)} shipments FAILED to join and are excluded from the map below.'}"
)

shipments_plot = shipments.dropna(subset=["plant_lat", "plant_lon", "mine_lat", "mine_lon"]).copy()

# --- filters ---
state_map = au.build_plant_state_map()
shipments_plot["state"] = shipments_plot["plant_id"].map(state_map)

col_a, col_b = st.columns(2)
with col_a:
    states = sorted(shipments_plot["state"].dropna().unique())
    selected_states = st.multiselect("Filter by state", states, default=[])

# Plant dropdown is scoped to the selected state(s), so a state+plant
# combination that returns zero rows (e.g. Jharkhand + a Gujarat plant)
# isn't reachable in the first place.
plant_pool = shipments_plot[shipments_plot["state"].isin(selected_states)] if selected_states else shipments_plot
with col_b:
    plants = sorted(plant_pool["plant_name"].unique())
    selected_plants = st.multiselect("Filter by plant", plants, default=[])

filtered = shipments_plot
if selected_states:
    filtered = filtered[filtered["state"].isin(selected_states)]
if selected_plants:
    filtered = filtered[filtered["plant_name"].isin(selected_plants)]

st.caption(f"Showing {len(filtered)} of {len(shipments_plot)} mapped shipments.")

if len(filtered) == 0:
    st.warning("No shipments match the current filter.")
else:
    plant_points = filtered.drop_duplicates("plant_id")[["plant_name", "plant_lat", "plant_lon"]]
    mine_points = filtered.drop_duplicates("mine_name")[["mine_name", "mine_lat", "mine_lon"]]

    # One trace holding every arc: interleave each shipment's (mine -> plant)
    # pair with a None to break the line between segments - the standard
    # way to draw many disconnected line segments in a single Scattergeo trace.
    arc_lat, arc_lon = [], []
    for _, row in filtered.iterrows():
        arc_lat += [row["mine_lat"], row["plant_lat"], None]
        arc_lon += [row["mine_lon"], row["plant_lon"], None]

    fig = go.Figure()
    fig.add_trace(go.Scattergeo(
        lat=arc_lat, lon=arc_lon, mode="lines",
        line=dict(width=0.6, color="rgba(160,60,60,0.35)"),
        hoverinfo="skip", showlegend=False,
    ))
    fig.add_trace(go.Scattergeo(
        lat=mine_points["mine_lat"], lon=mine_points["mine_lon"], mode="markers",
        marker=dict(size=6, color="#e34948"), name="Mines", text=mine_points["mine_name"],
        hovertemplate="%{text}<extra></extra>",
    ))
    fig.add_trace(go.Scattergeo(
        lat=plant_points["plant_lat"], lon=plant_points["plant_lon"], mode="markers",
        marker=dict(size=8, color="#2a78d6"), name="Plants", text=plant_points["plant_name"],
        hovertemplate="%{text}<extra></extra>",
    ))
    fig.update_geos(
        scope="asia",
        lataxis_range=[6, 38], lonaxis_range=[68, 98],
        showcountries=True, countrycolor="#999",
        showland=True, landcolor="#f0efe9",
        showocean=True, oceancolor="#dce8f0",
        showsubunits=True, subunitcolor="#ccc",
    )
    fig.update_layout(
        template="plotly_white",
        height=560, margin=dict(t=10, l=0, r=0, b=0),
        legend=dict(orientation="h", yanchor="bottom", y=0.01, x=0.01),
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption("🔵 Plants · 🔴 Mines · Lines: mine → plant shipments (Phase 3 optimal routing)")

st.divider()
st.subheader("Shipment detail")
st.dataframe(
    filtered[["plant_name", "mine_name", "distance_km", "tonnes_per_day", "cost_inr"]]
    .sort_values("tonnes_per_day", ascending=False)
    .reset_index(drop=True),
    width="stretch",
)
