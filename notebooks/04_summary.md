# Phase 4 Summary — Multi-Period Inventory-Transportation LP

## What this model solves

For each of 102 demand nodes, over all 58 days (2026-05-15 to 2026-07-11):
decide daily shipment tonnage from candidate mines, subject to a
stock-balance constraint carried day to day, to minimize total transport
cost plus a penalty for falling below each plant's real normative (safety)
stock level. Actual historical `consumption_tt` is exogenous (what really
burned, not a decision); the simulated stock trajectory is compared
against the real historical trajectory.

Reused from Phase 3, not rebuilt: the 103-node demand-node set and the
validated nearest-120-mines-per-plant candidate structure. One additional
node was excluded here specifically: **BUTIBORI TPP** has rows on only 5 of
58 days in the raw panel — a Phase 1 parsing gap (all 5 present days are
exactly the 5 dates that parse cleanly), not a real operational gap — so
Phase 4's scope is **102 nodes**.

## Task A0 — the real "Normative Stock Reqd." field

`parse_cea_reports.py` never extracted this column. A separate, read-only
script (`src/extract_normative_stock_days.py`) checked the raw source files
directly and found the field **is present and extractable on every one of
the 58 dates** — no 15-day flat-assumption fallback was needed:
- 53/58 files (older `.xls` layout) carry a dedicated "Normative Stock
  Reqd.(Days)" column, used directly.
- 5/58 files (newer `.xlsx` layout — the same 5 dates that parse cleanly)
  only carry "Normative Stock Required (TT)"; days were derived as
  `TT ÷ daily_requirement_TT`, verified to reproduce the same figure as the
  `.xls` days column for the same plant on nearby dates.

The value shifts once, cleanly, mid-window for most plants (a real CEA
policy revision around 2026-07-01, e.g. 26 → 22 days) — the **mode** across
each plant's observed days is used as its representative figure. Each
node's safety floor = sum over its constituent CEA plant(s) of
`normative_days_mode × avg_daily_requirement_tt`.

## Solve time and method

The **joint 58-day LP was attempted first and succeeded** — the
rolling-horizon fallback was not needed.

- Variables: 708,876 shipment + 5,916 stock + 5,916 shortfall = **720,708**
- Constraints: **38,222**
- Solved with CBC in **~28 seconds** to a proven **Optimal** solution
  (well inside the 30-minute time limit)

## The headline number — two different questions, not one

An earlier draft of this analysis flagged simulated shortfall any time
stock dipped below the **full** normative buffer (ratio < 1.0) and
compared that count directly to real `is_critical`. Independent
verification caught that this isn't a fair comparison: `is_critical` in
the real data fires only at a severe, near-crisis ratio (median
`real_stock/safety_floor` = **0.198** on days flagged critical, vs. 0.677
on days not flagged) — "below the full comfortable buffer" is a much
softer, far more common condition. Comparing the two conflates "the model
runs a thinner margin than the textbook target" with "the model causes
more real crises." The fix: derive the ratio that actually separates real
`is_critical=True` from `False` in the data itself (maximizing Youden's J
across a threshold sweep, not assuming a round number) and apply that
*same* ratio to the simulated trajectory.

| | Real history | Optimized — SOFT view (ratio < 1.0) | Optimized — MATCHED view (ratio < 0.25) |
|---|---:|---:|---:|
| Shortfall/critical plant-days (of 5,916) | 472 (8.0%) | 2,058 (34.8%) | **266 (4.5%)** |

The threshold was first derived at **0.245** (sensitivity 0.750,
specificity 0.996) by maximizing agreement with real `is_critical` on the
pipeline's own recomputed `real_ratio`, then corroborated and refined to
**0.25** using CEA's own published percentage (next section) — the two
are nearly identical, but 0.25 now has a direct, independent source.

### Corroboration: CEA's own published percentage, and why the 0.75 sensitivity gap only partly closes

CEA's raw reports publish their own "% of Actual Stock vis-à-vis Normative
Stock" figure directly — `parse_cea_reports.py` already locates this
column as a landmark but never captures its value. A new, read-only
script (`src/extract_pct_normative.py`, same pattern as the Task A0
extraction) captures it: **100% coverage — 138/138 rail-clean plants ×
58/58 dates.**

The pipeline's own `real_ratio` is a *recomputation* (real_stock ÷ a
single mode-based safety floor per plant), not CEA's actual number — and
Task A0 found normative days were revised mid-window (~26 → 22 days
around 2026-07-01). A constant denominator against a changing real
normative should disagree with CEA's published percentage right around
that date. Tested directly:

- **Divergence is 9.1× larger after the revision**: mean |real_ratio −
  CEA's published pct| = 0.013 before 2026-07-01, vs. 0.120 after. The
  constant-floor assumption is a real, measurable source of disagreement.
- **Using CEA's own published number instead of recomputing it, sensitivity
  jumps to 0.951** (from 0.75), specificity ~1.00 (0.9996) — a much
  better classifier. Its optimal threshold, **0.25**, independently
  reproduces **CEA's own official published definition of critical
  stock: "less than 25% of normative"** (Central Electricity Authority,
  Daily Coal Stock Report). Strong corroboration that the ratio-based
  approach is directionally right.
- **But this is a negative result for the simulated-side headline.** CEA's
  higher accuracy comes from using their actual published number, which
  doesn't exist for a hypothetical simulated trajectory. A follow-up test
  rebuilt `real_ratio` with a proper TIME-VARYING (not constant) safety
  floor, using actual per-day normative-days instead of a single mode —
  it still only reached **0.75 sensitivity**, no improvement. The
  constant-floor assumption explains *some* of the gap (divergence is
  real and measurable) but not *all* of it; a residual discrepancy in how
  CEA computes the figure internally remains unresolved by this data.

**Consequence**: the threshold is updated to the corroborated **0.25**,
but the **÷0.75 sensitivity-adjustment is kept** for the simulated-side
headline — nothing computable for simulated data reaches CEA's true
accuracy, so the adjustment (not the raw matched count) remains the more
honest approximation of what CEA would actually flag.

### The 0.75 sensitivity means the matched count is a floor, not the true figure

The ratio rule only catches 75% of real critical days — it **misses 118 of
472 (25%)**. Those 118 days have `real_ratio` between 0.247 and 0.709
(median 0.474), comfortably above the cutoff — by construction no ratio
threshold can ever catch them. So CEA's `is_critical` designation is **not
purely ratio-based**.

Before concluding the rule is simply imprecise, a second alternative was
tested: **absolute days-of-stock** (`real_stock ÷ daily_requirement`)
instead of a ratio-to-floor, using `plant_normative_stock_days.csv`. If
the missed days clustered at a common absolute day count, that would be
the better proxy — they don't. The 118 missed days' days-of-stock ranges
from **6.4 to 18.4 (median 12.3)**, no cluster, and the best-fit
days-of-stock threshold (6.5 days) performs no better than the ratio rule
(Youden's J 0.745 vs. 0.746, actually more false positives: 51 vs. 23).
The likely explanation, visible directly in the `remarks` field for
several missed days ("stock in transit", "railways to supply rakes on
priority", "GENCO to liquidate coal lying at the port and in transit"),
is that CEA's flag partly reflects **logistics-status judgment**, not a
pure stock-level formula — consistent with the CEA-published-pct finding
above that no purely quantitative proxy fully closes the gap.

**Practical consequence**: applying the ratio rule to the SIMULATED
trajectory likely undercounts what CEA would have flagged by a similar
~25% margin. Both figures are reported below — the adjustment is an
approximation (it assumes the same miss rate applies to simulated data)
and should be read as a rough correction, not an exact number.

| | Raw | Sensitivity-adjusted (÷0.75) |
|---|---:|---:|
| Matched shortfall plant-days | 266 (4.5%) | ~355 (6.0%) |
| Change vs. 472 real critical days | −206 (−43.6%) | −117 (−24.9%) |

**Either way, the model shows fewer crisis-level days than real history** —
a genuinely positive result, whether read as a ~44% reduction (direct
measurement) or a more conservative ~25% reduction (correcting for the
ratio rule's known blind spot). The soft view (34.8%) is still worth
reporting alongside both: it shows the model frequently runs below the
textbook-comfortable buffer even when it isn't in crisis, a useful signal
about margin, just not a "worse than reality" one.

**The daily trend explains the SOFT view's shape**: SOFT shortfall
plant-days start very high (71-78 of 102 plants, ~70-76%) in the first
week, then drop sharply to a stable ~27-30 plants by day 24 (a diagnostic
check on a 10-day subset showed candidate-mine capacity running at **99%
utilization** even though the aggregate daily consumption/capacity ratio
is a comfortable 1.49x — the nationwide gap between real, thinner starting
stock and the normative recommendation is a one-time catch-up demand
roughly as large as 10 days of ordinary consumption). The MATCHED view
stays low and roughly flat throughout, consistently at or below the real
`is_critical` line — see the notebook chart.

*(One more artifact worth flagging: shortfall drops sharply on the very
last day, 2026-07-11 — a classic finite-horizon LP effect. With no day 59
to plan for, the optimizer has no incentive to maintain stock beyond what
day 58 needs. Treat the last 1-2 days as an edge effect, not a genuine
improvement.)*

## Where the model actually helps — and where it doesn't (MATCHED threshold)

The comparison is a genuine trade-off, not a uniform win or loss. All
numbers below use the fair MATCHED threshold, not the soft one.

**Most improved** (real critical-days → matched shortfall-days):
- MAHAN TPP: 57 → 0 (critical almost the entire real window, essentially solved)
- RAYALASEEMA TPS: 51 → 0
- ADANI POWER LIMITED TIRODA TPP: 46 → 0
- DAMODARAM SANJEEVAIAH TPS: 41 → 0
- SINGARENI TPP: 35 → 3
- GANDHI NAGAR TPS: 31 → 0

These are plants that were badly served historically despite having
reasonably reachable mines — better routing (not more national capacity)
essentially fixes them.

**A worked example of why the threshold matters**: KORADI TPS had 0 real
critical days and 57 SOFT shortfall days — at first glance a big
regression. At the matched threshold it's **0 shortfall days**. It was
never actually near crisis, just running below the textbook-comfortable
buffer, and does not belong on a "problem plant" list.

**Worse under optimization: only 6 of 102 plants** (down from 85 under the
soft threshold) — BELLARY TPS (0→56), TUTICORIN TPS (0→46), KUDGI STPP
(0→38), NTPL TUTICORIN TPP (27→51), PARAS TPS (0→16), AMRAVATI TPS
(13→19). Two further checks on these six:

1. **Do they recover, or does it compound?** 4 of the 6 (BELLARY, TUTICORIN
   TPS, KUDGI, NTPL TUTICORIN) show a **one-way, non-recovering decline**:
   fine in the first half of the window, then cross into shortfall and
   *stay* there for the rest of it (Kudgi: shortfall on only 9 of the
   first 29 days, then all 29 of the last 29). They are being
   progressively run down, not intermittently under-served — because the
   shortfall penalty is flat per tonne regardless of distance,
   cost-minimization prioritizes cheaper-to-reach plants in their shared
   mine pool on *every* day, so once these plants fall behind they keep
   losing that competition and never catch back up. The other 2 (PARAS
   TPS, AMRAVATI TPS) show the opposite — a temporary mid-window dip that
   fully resolves by the end — genuinely milder, different cases.
2. **Are they even in scope?** TUTICORIN TPS and NTPL TUTICORIN TPP both
   have `mode_of_transport = RAIL-SEA` in the real panel, not pure `RAIL`
   — they're genuinely part-sea-supplied coastal plants. This
   domestic-rail-only model has no way to see that supply channel, so
   their "worse" result is partly a **scope artifact**, not a rail-network
   finding. **Worse-plant count: 6 total, 4 if the sea-supplied pair is
   excluded as out of scope.**

Investigating the remaining, genuinely-rail-scoped cases (BELLARY,
TUTICORIN TPS, KUDGI — the three largest by magnitude): each has ~120
candidate mines with 14-20x its own demand in capacity individually —
shipping to them in isolation is easy. The real problem is they're the
FARTHEST, most expensive-to-reach members of a ~60-68-plant group sharing
the same regional mine pool (Bellary's nearest usable mine is 567 km away,
Kudgi's is 548 km, vs. much shorter hauls for most of the rest of the
group), and that shared pool's 10-day demand-plus-floor-gap (20-22M
tonnes) genuinely exceeds its capacity (18-19M tonnes) — verified directly,
not assumed. This is the model correctly surfacing a real, worsening
rail-linkage disadvantage, not a bug: cost-minimization rationally and
*repeatedly* prioritizes the cheaper-to-reach plants in a capacity-tight
group, so the farthest members lose that competition every day and the
gap compounds rather than averages out.

## Cost comparison

| | 58-day total |
|---|---:|
| Naive nearest-mine baseline (Phase 2 actual / Phase 3 single-day ×58) | ₹3,009.2 crore |
| Phase 4 optimized transport cost | ₹6,175.1 crore |
| Phase 4 shortfall penalty incurred | ₹1,276,639.6 crore |
| Phase 4 combined objective | ₹1,282,814.7 crore |

Transport cost alone is ~2x the naive baseline — expected, since Phase 4
must ALSO fund the fleet-wide catch-up to the normative floor, not just
match daily consumption (Phase 3's single-period model already showed a
capacity-constrained optimum costs more than the unconstrained naive
baseline; Phase 4 compounds that with the floor-rebuild requirement). The
shortfall penalty figure is enormous **by design** — it uses a placeholder
weight (₹32,494.50/tonne = 50× Phase 3's average transport cost per tonne)
specifically chosen to make the solver avoid shortfall whenever *any*
physically feasible route exists; it should be read as "how much the model
is being pushed to avoid this," not as a real rupee cost. A materially
different penalty weight would shift how much shortfall the model tolerates
in exchange for lower transport spend — that trade-off is a modeling
choice, not a finding. (Naive baseline scope note: it includes BUTIBORI
TPP, which Phase 4 excludes for data-coverage reasons — a small, additional
scope mismatch layered on the 58×-single-day scaling.)

## Limitations

- **PERFECT FORESIGHT — arguably the single largest caveat in this whole
  model.** The joint 58-day LP knows every plant's future consumption for
  all 58 days exactly, before deciding day-1 shipments. Real dispatchers
  don't have that — they'd be planning against forecasts, not certainty.
  The entire "266 vs. 472" / "~44% (or ~25% sensitivity-adjusted) fewer
  crises" result is an **idealized upper bound on what optimization could
  deliver with clairvoyance**, not an operationally achievable target — a
  real forecast-driven system would do worse than this, by an amount this
  model cannot estimate.
- **No transit lag** — shipments are modeled as arriving the same day
  they're sent. Real rail transit takes days; this understates how much
  lead time would actually be needed to close the normative-floor gap.
- **Constant daily mine capacity** — each mine's daily cap is Phase 3's
  annual-production/365 estimate, held fixed across all 58 days. Real
  mines neither stockpile unused capacity across days nor necessarily flex
  output upward on demand.
- **Placeholder shortfall penalty** (₹32,494.50/tonne, 50× Phase 3's average
  transport cost) — not a real cost; the cost/shortfall trade-off shown
  above would shift under a different weight.
- **The matched threshold (0.25) is corroborated, but the sensitivity gap
  on SIMULATED data is not fully resolved.** 0.25 matches CEA's own
  published definition of critical stock almost exactly, and using CEA's
  actual published percentage (real trajectory only) reaches 0.951
  sensitivity. But nothing computable for the simulated trajectory — not
  even a time-varying safety floor — exceeds ~0.75 sensitivity against
  real `is_critical`, so the ÷0.75 sensitivity-adjustment is retained for
  the simulated-side headline. The residual gap likely reflects
  logistics/qualitative judgment in CEA's real flag (see remarks text
  above) that no stock-level formula can fully reconstruct.
- **Domestic-rail-only scope misjudges genuinely sea-supplied plants.**
  2 of the 6 matched-threshold "worse" plants (TUTICORIN TPS, NTPL
  TUTICORIN TPP) are `RAIL-SEA` in the real panel, not pure `RAIL` — this
  model has no sea-import supply option, so it can only ever source them
  from the same contested domestic mine pool as everyone else. The
  genuinely rail-only worse count is 4, not 6.
- **End-of-horizon effect** on the last 1-2 days of the window (see above)
  — an LP modeling artifact, not a genuine late-window improvement.
- **Inherited from Phases 2-3**: 107/138 (now 102/138 after the BUTIBORI
  TPP exclusion) plant scope, ₹1.5/tonne-km placeholder tariff,
  straight-line×1.35 approximate distances, nearest-120 mine neighborhood
  (empirically validated in Phase 3, not re-derived here).

## Deliverables

- `src/extract_normative_stock_days.py` — Task A0 extraction script
- `data/processed/plant_normative_stock_days.csv` — 191 plants' normative-days figures
- `src/extract_pct_normative.py` — extracts CEA's own published "% vis-à-vis normative" figure (100% coverage)
- `data/processed/plant_pct_normative.csv` — 191 plants' published percentages, per date
- `src/phase4_multiperiod_lp.py` — the model, runnable standalone
- `notebooks/04_multiperiod_lp.ipynb` — builds inputs, solves, comparison, charts
- `data/processed/multiperiod_lp_solution.csv` — 22,721 nonzero (mine, plant, day) shipments
- `data/processed/multiperiod_stock_trajectories.csv` — 5,916 (plant, day) rows: simulated stock, real stock, real `is_critical` flag, plus both shortfall views (`simulated_shortfall_flag` = soft, `simulated_shortfall_flag_matched` = matched-threshold) and the underlying `real_ratio`/`sim_ratio` columns
- `data/processed/phase4_metrics.json` — headline cost/shortfall numbers above
