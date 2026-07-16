"""Network Map - plants, mines, and Phase 3's chosen single-day routes."""

import pandas as pd
import pydeck as pdk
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
with col_b:
    plants = sorted(shipments_plot["plant_name"].unique())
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
    plant_points = filtered.drop_duplicates("plant_id")[["plant_name", "plant_lat", "plant_lon"]].rename(
        columns={"plant_lat": "lat", "plant_lon": "lon"}
    )
    mine_points = filtered.drop_duplicates("mine_name")[["mine_name", "mine_lat", "mine_lon"]].rename(
        columns={"mine_lat": "lat", "mine_lon": "lon"}
    )

    arc_layer = pdk.Layer(
        "ArcLayer",
        data=filtered,
        get_source_position=["mine_lon", "mine_lat"],
        get_target_position=["plant_lon", "plant_lat"],
        get_source_color=[227, 73, 72, 140],
        get_target_color=[42, 120, 214, 140],
        get_width=1,
        pickable=True,
    )
    plant_layer = pdk.Layer(
        "ScatterplotLayer",
        data=plant_points,
        get_position=["lon", "lat"],
        get_fill_color=[42, 120, 214, 200],
        get_radius=12000,
        pickable=True,
    )
    mine_layer = pdk.Layer(
        "ScatterplotLayer",
        data=mine_points,
        get_position=["lon", "lat"],
        get_fill_color=[227, 73, 72, 200],
        get_radius=9000,
        pickable=True,
    )

    view_state = pdk.ViewState(latitude=22.5, longitude=80.0, zoom=4.0, pitch=20)
    st.pydeck_chart(
        pdk.Deck(
            layers=[arc_layer, plant_layer, mine_layer],
            initial_view_state=view_state,
            map_style=None,
            tooltip={"text": "{plant_name}\n{mine_name}"},
        )
    )
    st.caption("🔵 Plants · 🔴 Mines · Arcs: mine → plant shipments (Phase 3 optimal routing)")

st.divider()
st.subheader("Shipment detail")
st.dataframe(
    filtered[["plant_name", "mine_name", "distance_km", "tonnes_per_day", "cost_inr"]]
    .sort_values("tonnes_per_day", ascending=False)
    .reset_index(drop=True),
    width="stretch",
)
