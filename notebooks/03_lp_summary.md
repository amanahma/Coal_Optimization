# Phase 3 Summary — Single-Period Transportation LP

## What this LP solves

For one representative day, assign coal tonnage from mines to plants to
minimize total rail transport cost, subject to:
- **Demand**: each plant must receive at least its average daily
  `consumption_tt` (over the 58-day panel window), converted to tonnes.
- **Supply**: each mine cannot ship more than its estimated daily capacity
  (annual 2019-2020 production in MT ÷ 365 — an explicit uniform-output
  **assumption**, not a measured daily figure).
- **Cost**: `approx_rail_km × tonnes × ₹1.5/tonne-km` — the same placeholder
  tariff as the Phase 2 baseline, so the two are comparable.

Scope: the same **107 of 138 rail-clean plants** with a confirmed CEA→WRI
name match used in Phase 2 (77.5% of plants, 79.9% of rail consumption —
re-verified at the top of `src/phase3_transportation_lp.py`, which halts if
this drifts from Phase 2's stated figure). Three WRI coordinate nodes
(Chhabra, Suratgarh, North Chennai) are each reported by CEA as multiple
separate generating units at one physical location; these collapse to a
single LP demand node with summed demand, so the LP has **103 demand nodes**
representing the 107 matched plants.

## Getting to a feasible model

The nearest-12-mines-per-plant candidate list (`plant_mine_distances_filtered.csv`)
was built for Phase 2's single-nearest-mine baseline, which never needed a
mine to cover more than one plant's full demand. Reused as-is for an LP that
must satisfy every plant's full demand simultaneously, it is **infeasible**:

1. 18/103 plants can't individually cover their own demand from their
   nearest 12 mines — widening those plants' candidate lists (to ~1.5x
   demand headroom, using coordinates already in the local mines Excel
   file) fixes this but the LP is **still infeasible**.
2. An exact max-flow/min-cut check (not a guess) shows **40 plants sit in a
   genuine regional bottleneck**: their combined demand exceeds what their
   *shared* pool of nearby mines can deliver simultaneously, by roughly
   553,000 tonnes/day. This reflects real India coal geography — clusters
   of large stations near the same handful of coalfield-adjacent mines
   (Eastern coal belt: Jharkhand/Chhattisgarh/Odisha/West Bengal) and a
   Southern cluster with no coalfield nearby at all — not a data error.
3. Rather than escalate straight to unrestricted access to all 459 local
   mines, a **bounded nearest-N sweep** was tested first, to check whether
   full national access was genuinely necessary or just the first thing
   tried:

   | Neighborhood | Feasible? | Residual shortfall (tonnes/day) |
   |---|---|---:|
   | nearest-40  | No  | ~317,000 |
   | nearest-80  | No  | ~123,000 |
   | nearest-110 | No  | ~10,600 |
   | **nearest-120** | **Yes** | **0** |

   nearest-40 is clearly not enough — several Rajasthan/Punjab plants sit
   near only small local lignite mines, and by pure distance the nearest
   major coalfield mine (e.g. Amlohri, Nigahi, Jayant in Madhya Pradesh)
   doesn't enter their candidate list until roughly rank 60-70 of 459. But
   the threshold is sharp: infeasible at 110, feasible at 120. **Every
   plant was given a uniform nearest-120 candidate neighborhood** — wide
   enough to be feasible, but still a bounded, geographically defensible
   model rather than literal full-national access. (For the record: solving
   with full 459-mine access instead gives a total cost only ~1.1% lower
   than the nearest-120 result below — nothing of substance was lost by not
   going further.) The LP then solves to **Optimal**.

## The cost comparison — and why it goes the "wrong" way

| | Baseline (Phase 2, nearest-mine, unconstrained) | LP (capacity-constrained optimum) |
|---|---:|---:|
| Total daily cost | ₹51.88 crore/day | ₹93.04 crore/day |
| Cost per tonne | ₹362.40/tonne | ₹649.89/tonne |
| Median plant-to-mine distance | 218 km | 334 km (demand-weighted avg) |

*(Baseline converted to a daily figure by dividing its 58-day accumulated
total by 58 days, matching the LP's own 58-day-average demand basis.)*

The LP costs **~79% more** than the baseline. This is not the optimization
failing — it's the baseline being unrealistic. The naive nearest-mine
baseline silently assumes every plant can draw its *entire* daily
requirement from its single nearest mine with **no capacity limit**. That's
physically impossible once dozens of plants share the same few large,
conveniently-located mines. The LP respects each mine's real
production-derived capacity; once that constraint binds, coal has to travel
farther, and the true, achievable cost is higher than the baseline's naive
lower bound. ₹93.0 crore/day is the realistic capacity-constrained figure;
₹51.9 crore/day was never actually deliverable at this scale.

**A quieter finding worth noting**: even with a nearest-120 candidate pool
per plant (455 distinct mines available across all plants combined), the
optimal solution uses only **348 of them**. Nothing in the model
artificially restricts which mines get used within that neighborhood —
cost-minimization did that bounding on its own, because using nearby,
efficient mines is what minimizes ∑(distance × tonnes) in the first place.

## Where the LP actually adds value: reassignment trade-offs

The real comparison worth making isn't "LP cost vs. an unachievable
baseline" — it's *how* the LP routes around contested mines given the same
capacity limits. 94 of 103 plants' top-choice mine differs from the naive
nearest mine. The starkest examples are in Rajasthan/Punjab: SURATGARH,
TALWANDI SABO, GOINDWAL SAHIB, RAJIV GANDHI TPS, MAHATMA GANDHI TPS, and
INDIRA GANDHI STPP all share the same naive-nearest small lignite mine
(Barsingsar Mine or Matasukh & Kasnau, ~280-640 km away) — a mine that
obviously cannot supply six large stations at once. The LP instead routes
these plants to major Madhya Pradesh coalfield mines (Amlohri, Nigahi,
Jayant, Block-B), 1,000-1,470 km away — an extra 670-1,100 km per plant, but
a shipment that's actually deliverable. Conversely, plants like NIGRI TPP,
PAINAMPURAM TPP, and TUTICORIN TPS keep their naive nearest mine unchanged
(`distance_delta_km` ≈ 0) — their local mine had enough spare capacity for
them regardless of what else was competing for it, so the naive heuristic
happened to already be optimal there. That's the value optimization adds:
it sees contention a plant-by-plant naive rule cannot.

## Limitations

- **Single-period simplification.** One representative day (58-day-average
  demand per plant). No inventory or time dimension — that's Phase 4.
- **Daily capacity from annual production is an assumption.**
  `annual_MT × 1,000,000 / 365` assumes uniform year-round mine output; real
  mines have shutdowns, seasonal variation, and their own logistics limits.
- **107/138 (77.5%) plant scope**, same caveat as Phase 2 — the 31 unmatched
  plants (mostly commissioned after the WRI dataset's ~2021 snapshot) are
  excluded from this LP entirely.
- **Candidate mine list required escalation from nearest-12 to a uniform
  nearest-120 neighborhood** to reach feasibility — verified by sweep
  (40/80/110 all infeasible, 120 feasible), not assumed. Still a bounded,
  geographically defensible neighborhood, not literal full-national access
  — see "Getting to a feasible model" above.
- **The LP-vs-baseline comparison is not "which is cheaper."** The baseline
  is not actually achievable at this scale; treat ₹93.0 crore/day as the
  realistic capacity-constrained estimate and ₹51.9 crore/day as a naive
  lower bound that ignores supply constraints, not a target the LP failed
  to beat.
- **Tariff (₹1.5/tonne-km) and distance (straight-line × 1.35) are the same
  placeholders as Phase 2** — see `notebooks/02_eda_summary.md`; unchanged
  here.

## Deliverables

- `src/phase3_transportation_lp.py` — the model, runnable standalone
- `notebooks/03_transportation_lp.ipynb` — builds inputs, solves, comparison, examples
- `data/processed/lp_solution.csv` — 441 nonzero (mine, plant) shipments with distance and cost
- `data/processed/lp_vs_baseline_comparison.json` — the cost/distance comparison numbers above
