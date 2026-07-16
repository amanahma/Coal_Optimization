# Phase 2 Summary — Rail-Linked Coal Supply, Descriptive EDA

## The cleaned panel

| Step | Rows | Plants |
|---|---:|---:|
| Raw CEA panel | 11,015 | 191 |
| Rail-only filter (`mode_of_transport` contains "RAIL") | 8,037 | 141 |
| State typo fix (Chhatisgarh/Uttar Pardesh/West Bangal → correct spelling) | 8,037 | 141 |
| **State mis-tagging bug fix** (see below) | 8,037 | 141 |
| Idle-plant exclusion (MIHAN TPS, TCP LIMITED/TCP Limited) | 7,921 | 138 |

The rail-only filter drops 2,978 rows across 50 plants that never move coal by rail; by volume, the
excluded modes are PITHEAD (31,802.5 tt consumption), SEA (8,404.8 tt), ROAD (8,398.0 tt) and SEA-ROAD
(21.3 tt) — pithead plants are the largest exclusion, as expected (no rail leg to model).

**Name-match coverage:** 107 of the 138 plants in the final clean panel (77.5%) have a human-confirmed WRI
name match, representing **79.9% of total rail consumption_tt**. The 31 unmatched plants are mostly
commissioned after the WRI dataset's ~2021 snapshot (Ghatampur, Khargone, Jawaharpur, Khurja, Buxar, etc.)
and have no reliable coordinate join.

## Key findings

1. **A real data-quality bug was found and fixed, not just a typo.** On 53 of the 58 dates, ~62-63% of
   rows get stamped with the wrong `state` value — a nationwide block of plants (Maharashtra, UP, Punjab,
   Chhattisgarh, etc.) all got overwritten to `"West Bengal"`, almost certainly a section-header
   carry-forward bug in the source report parsing. Before the fix, raw state totals showed West Bengal at
   58,613 tt of rail consumption vs. 8,076 tt for the 2nd-place state — implausible on its face. The fix
   recovers each plant's true state from the 5 dates that parsed cleanly; 3 plants with no clean-date
   coverage are marked `"Unknown"` rather than guessed, and dropped from state-level charts only.
   `parse_cea_reports.py` itself was **not** modified, per the task constraints — the fix lives in
   `src/build_rail_clean_panel.py`.

2. **System-wide stock is declining, not flat or seasonal.** Total stock across all 138 rail-fed plants
   fell 24% over the 58-day window (37,916 → 28,769 thousand tonnes), with no rebound in this window.
   Median days-of-cover fell in step, from ~18 days to ~14 days. 103 of 138 plants (75%) are structurally
   net-depleting (average daily receipt < average daily consumption) — that's the plant-level mechanism
   behind the fleet-wide decline. Wanakbori TPS, Rajiv Gandhi TPS and Obra TPS lead the depletion list.

3. **Criticality is concentrated, not broad.** Only 21.7% of plants (30/138) were ever critical, but the
   worst offenders are critical almost the entire window — Kothagudem TPS (NEW) 58/58 days, Mahan TPP
   57/58, Buxar TPP 56/58. 9.8% of all rail plant-days were critical fleet-wide, driven by this small,
   chronically-stressed group rather than a uniform shortage.

4. **State-level patterns, once corrected:** Maharashtra and Uttar Pradesh are the two largest rail coal
   consumers (15,250 and 13,667 thousand tonnes). Cover varies more than consumption: Punjab and Jharkhand
   hold the deepest buffers (~27-29 days average) despite modest consumption, while Telangana and Andhra
   Pradesh run the thinnest (~8-10 days) — consistent with several AP/Telangana plants appearing in the
   top-15 critical-days list.

## Baseline policy (Task C) — the number Phase 3 must beat

Naive baseline: each matched plant sources 100% of its coal from its single nearest mine
(`rank == 1` in `plant_mine_distances_filtered.csv`), using `approx_rail_km` (straight-line distance × 1.35).

- **Baseline total transport cost: ₹3,009.2 crore** (₹30,092,043,000), using a **placeholder** tariff of
  **₹1.5 per tonne-km** — not a sourced real rail freight tariff.
- **Baseline stockout rate: 7.75%** of plant-days, matched 107-plant subset only.
- For comparison, the full 138-plant fleet's stockout rate is **9.80%** — higher, because the unmatched
  (mostly newer) plants run hotter on average. Beating 7.75% on the matched subset alone understates the
  real-world target; Phase 3 should keep the full-fleet number in view too.

Saved to `data/processed/baseline_metrics.json`.

## Limitations

- **Coordinate coverage is 77.5% of plants / 79.9% of volume**, not the full fleet. Task C's baseline (and
  any future map-based or distance-based analysis) reflects the matched subset only; the unmatched ~20% of
  volume — skewed toward newer plants — is systematically excluded, not missing at random.
- **The ₹1.5/tonne-km tariff is a placeholder**, not a researched real Indian rail freight rate. All
  baseline cost figures scale linearly with this assumption and should be treated as directionally
  indicative, not an absolute rupee figure, until a real tariff schedule is substituted.
- **Distances are straight-line × 1.35, not actual rail-network routing distance.** This approximation
  (from `plant_mine_distances_filtered.csv` / `filter_nearest_mines.py`) will over- or under-state true
  rail-km for plants and mines not well-served by direct rail corridors; it's a reasonable placeholder for
  a baseline, not a routing-accurate figure.
