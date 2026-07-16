# Rail-Linked Coal Supply Optimization

Could better rail routing have kept India's coal-fired power plants above
crisis-level stock over a real 58-day window? This project builds that
model from CEA's own daily coal-stock reports and answers the question
with a multi-period transportation linear program, stress-tested against
mine outages, capacity cuts, and demand surges.

## The problem

Coal accounts for roughly 48% of Indian Railways' freight tonnage, and
freight is roughly 65% of IR's revenue — moving coal to power plants is
one of the railway system's largest and most schedule-sensitive jobs.
When it goes wrong, it goes wrong nationally: the May 2022 coal crisis saw
around 1,900 passenger train services cancelled to free up track capacity
for coal rakes. This project asks a narrower, checkable version of that
problem: given 138 rail-fed thermal power plants' real daily stock and
consumption over a 58-day window, and the nearest coal mines each could
plausibly draw from, how much of the stockout problem is a *routing*
problem — solvable with better mine-to-plant assignment — versus a
*capacity* problem that no amount of optimization fixes?

## Headline results

- **The naive "always use the nearest mine" baseline costs ₹51.88
  crore/day — but it was never actually achievable.** It ignores mine
  capacity entirely, assuming every plant can draw unlimited coal from
  its closest mine. Once capacity limits are respected, the realistic
  capacity-constrained optimum costs **₹93.04 crore/day — 79% more**.
  That's not the optimizer making things worse; it's the honest price of
  a constraint the naive baseline pretended didn't exist.
- **Optimized routing shows 266 crisis-level plant-days over 58 days,
  versus 472 in the real historical data (43.6% fewer)** — or, after
  correcting for a known ~25-percentage-point sensitivity gap in how the
  model's threshold catches real crises, **~355 vs. 472 (24.9% fewer)**.
  Report both. **The model has perfect foresight — it knows all 58 days
  of demand in advance before making day-1 decisions — so this is an
  idealized upper bound on what optimization could achieve, not an
  operationally achievable target.** A real dispatcher working from
  forecasts, not certainty, would do worse than this.
- **A single major mine going offline for 29 days costs ~₹2.4 crore in
  forced rerouting to farther mines, while leaving delivered tonnage
  essentially unchanged** — the damage is almost entirely a cost story,
  not a stockout story. Advance warning of that specific outage turned
  out to have no measurable value (the computed "value of warning" was
  ~1.5×10⁻⁸ of the objective — indistinguishable from solver noise).
- **The fleet's effective breaking point is between a 30% and 40%
  mine-capacity cut** (a monsoon-disruption proxy): shortfall roughly
  doubles at 30% but nearly quadruples at 40% — the system has real but
  limited slack, and it runs out abruptly, not gradually.

![Optimized routing vs. real history](docs/hero_chart.png)

*Plants below crisis-level stock, day by day: the optimized model (red)
stays flat and low while real history (blue) climbs through the second
half of the window. Full chart context in
[`notebooks/04_summary.md`](notebooks/04_summary.md).*

## Data sources

| Source | Provides | Real / derived | Vintage |
|---|---|---|---|
| CEA Daily Coal Stock Reports (npp.gov.in) | Daily stock, consumption, receipts, normative requirement per plant | Real, scraped | 58 days, 2026-05-15 to 2026-07-11 |
| WRI India coal plant nodes (`data/external/india_coal_plants_nodes.csv`) | Plant lat/lon coordinates | Real (third-party) | **~2021 snapshot** — max commissioning year in the file is 2018 |
| Indian Coal Mines Dataset, Jan 2021 (`data/external/`) | Mine lat/lon, annual production | Real (third-party) | Production data for 2019-2020 |
| `plant_name_mapping_REVIEW.csv` | CEA plant name → WRI plant name join key | **Derived + human-reviewed** | 108 of 141 rail-fed plants confirmed by manual review |
| `plant_mine_distances_filtered.csv` | Nearest-12 candidate mines per plant, by distance | Derived (straight-line km × 1.35 circuity factor) | — |
| `plant_normative_stock_days.csv`, `plant_pct_normative.csv` | CEA's own normative-stock-days and published stock-adequacy percentage, extracted from the raw reports | Real, extracted (not in Phase 1's original parse) | Same 58-day window |

**Because the WRI plant dataset is a ~2021 snapshot, 31 of the 138
rail-fed plants have no coordinate match and are excluded from every
model in this project (Phases 3-5 run on 102-103 nodes, not 138).** These
are mostly plants commissioned after ~2021: Ghatampur, Khargone,
Jawaharpur, Khurja, Buxar, and 26 others. This is a real, material scope
limitation, not a rounding gap — see Limitations.

## Method, phase by phase

- **Phase 1 — Parsing.** CEA publishes these reports in two different
  spreadsheet layouts depending on date; a header-detecting parser
  handles both and produces one long-format panel (11,015 rows, 191
  plants).
- **Phase 2 — Cleaning & naive baseline.** Filters to rail-fed plants
  only, fixes state-name data-quality issues (including a real
  section-header-carry-forward bug found in the raw reports), and
  computes a naive "every plant sources 100% from its nearest mine"
  baseline cost — the number Phase 3 is measured against.
- **Phase 3 — Single-period transportation LP.** For one representative
  day, assigns coal tonnage mine→plant to minimize transport cost subject
  to plant demand and mine capacity. Required widening the candidate mine
  list from a naive nearest-12 to an empirically-validated nearest-120 to
  reach feasibility — narrower lists left several plants structurally
  unreachable.
- **Phase 4 — Multi-period inventory LP.** Extends Phase 3 across all 58
  days with a stock-balance recursion and a soft (never-infeasible)
  safety-stock constraint, then compares the simulated trajectory against
  what actually happened.
- **Phase 5 — Scenario analysis.** Stress-tests the Phase 4 model — mine
  outages, fleet-wide capacity cuts, demand surges, long-haul
  restrictions — one variable at a time, plus a foresight test isolating
  the value of advance warning from the cost of the disruption itself.

Full mathematical formulation (decision variables, constraints, problem
size, every parameter's value and provenance) is in
[`docs/formulation.md`](docs/formulation.md).

## Repository structure

```
data/
  raw/            Parsed (not yet cleaned) CEA panel — output of Phase 1
  external/       Third-party datasets (WRI plant nodes, coal mines dataset)
  processed/      Every derived/model output: cleaned panels, name mapping,
                  mine distances, LP solutions, scenario results (JSON/CSV)
src/              One script per phase, runnable standalone; phase4/phase5
                  import phase3/phase4 rather than duplicating logic
notebooks/        One notebook + one *_summary.md per phase (02-05);
                  the summaries are the readable version of each phase's findings
docs/             This formulation doc and the hero chart
streamlit_app.py  App entry point (Overview page)
pages/            The app's other 4 pages (Streamlit's file-based multipage convention)
app_utils.py      Shared @st.cache_data loaders for the app — read-only, no pulp import
```

## The app

A read-only Streamlit app presents these results interactively: a map of
Phase 3's chosen routes, per-plant stock trajectories with a live
shortfall-threshold slider and a live tariff-rescaling slider, the full
Phase 5 scenario/fragility results, and the method/limitations in one
place. It loads only precomputed `data/processed/*.csv|json` — it never
imports `pulp` and never re-solves anything.

Run locally:

```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## How to reproduce

**Not fully reproducible from a clean checkout** — see the note below the
commands. What *is* reproducible, from the committed `data/` files:

```bash
# 1. Rail-only clean panel from the parsed raw panel (fast, seconds)
python src/build_rail_clean_panel.py

# 2. Single-period transportation LP (fast, ~10-30s)
python src/phase3_transportation_lp.py

# 3. Multi-period inventory LP over 58 days (slow, ~30-60s — one 720K-variable solve)
python src/phase4_multiperiod_lp.py

# 4. Scenario analysis (very slow, ~15-20 minutes — 16 LP solves)
python src/phase5_scenarios.py
```

Or run all four in order with `python src/run_all.py` (see that file's
docstring for the same timing notes).

**What's excluded and why:**
- `src/download_cea_coal.py` (Phase 0) needs live network access to
  npp.gov.in and isn't part of the reproducible chain — the already-parsed
  output (`data/raw/cea_coal_panel.csv`) is committed instead.
- `src/match_plant_names.py`'s output
  (`data/processed/plant_name_mapping_REVIEW.csv`) was **hand-reviewed** —
  108 of 141 proposed name matches were manually confirmed or rejected.
  Re-running the script would overwrite that review with unreviewed
  proposals. The reviewed file is committed and used as-is.
- `src/filter_nearest_mines.py`'s input (the full, unfiltered
  plant-mine distance matrix) was not preserved in this repo snapshot;
  only its output, `data/processed/plant_mine_distances_filtered.csv`, is
  committed, and that's what every downstream phase actually reads.
- `src/extract_normative_stock_days.py` and `src/extract_pct_normative.py`
  read the raw CEA report files (58 `.xls`/`.xlsx` files) directly from
  the folder they were originally downloaded to, which is outside this
  repo. Their outputs are committed and used as-is.

## Limitations

Ordered roughly by how much each would change the conclusions if relaxed:

1. **Perfect foresight.** The multi-period LP (Phases 4-5) knows all 58
   days of demand before deciding day-1 shipments. Every headline
   shortfall-reduction number is an idealized upper bound on what
   optimization could achieve with clairvoyance, not an operationally
   achievable target under real forecast uncertainty.
2. **No transit lag.** Coal is modeled as arriving the same day it's
   shipped. Real rail transit takes days, which would tighten the
   effective planning horizon and likely reduce the achievable benefit.
3. **Constant daily mine capacity** (annual production ÷ 365, held fixed
   across all 58 days). Real mines don't produce uniformly day-to-day,
   and this specifically makes the Phase 5 monsoon-cut scenario a crude,
   flat-percentage proxy for what's actually a seasonal, regionally
   uneven disruption.
4. **Placeholder tariff (₹1.5/tonne-km) and shortfall penalty
   (₹32,494.50/tonne, chosen as 50× the average transport cost per
   tonne).** Neither is a sourced real number; every rupee figure in this
   project scales with these two assumptions.
5. **Straight-line distance × 1.35 circuity factor**, not actual rail
   route distances or real freight corridors.
6. **102-103 of 138 rail-fed plants** (Phases 3-5) — the 31 plants
   without a WRI coordinate match (mostly commissioned after the ~2021
   WRI snapshot) are excluded entirely, not modeled as unconstrained.
7. **Uniform nearest-120 candidate mine neighbourhood.** Empirically
   validated in Phase 3 (narrower lists left several plants
   structurally unreachable; nearest-120 was the smallest list that
   worked) but still a modeling restriction, not literal full access to
   every mine in India.
8. **The matched shortfall threshold (0.25) was calibrated on CEA's own
   published stock-adequacy percentage, but is applied to this pipeline's
   *recomputed* stock ratio — two scales shown to diverge** (mean
   |difference| 0.013 before a mid-window normative-stock revision,
   0.120 after it). The 0.25 threshold is not simultaneously "derived
   from our data" and "identical to CEA's rule" — it was validated
   against CEA's number and then applied to a different, related number.
   The practical effect is small (264 vs. 266 shortfall-days of 5,916 —
   under 0.1 percentage points) but the distinction matters for how the
   threshold should be described. Applying it to the model's own
   simulated trajectory (which has no CEA-published equivalent to
   calibrate against directly) only reaches 0.75 sensitivity against real
   crisis labels — hence the sensitivity-adjusted figures reported
   alongside every raw shortfall-day count.
9. **Scenarios (Phase 5) are illustrative, not probabilistic.** No
   likelihood is attached to any of them. "Plants X/Y/Z go critical under
   a 30% capacity cut" is a statement about model sensitivity to an
   exogenously-chosen shock size, not a forecast that it will happen.

## What I'd do next

1. **Add transit lag** — even a fixed 1-2 day rail transit assumption
   would materially change the achievable pre-positioning window and is
   the most realistic near-term improvement to the model.
2. **Replace perfect foresight with stochastic or rolling-horizon
   demand** — solve day-by-day against a forecast (with uncertainty),
   not against the realized future, to get an operationally honest
   estimate of the achievable benefit instead of an upper bound.
3. **Source real freight tariffs and a real shortfall/stockout cost**,
   replacing the ₹1.5/tonne-km and ₹32,494.50/tonne placeholders — every
   cost figure in this project is currently only directionally
   meaningful, not an absolute rupee estimate.
4. **Extend to the 31 unmatched plants** by geocoding them directly
   (rather than relying on the ~2021 WRI snapshot), which would restore
   full 138-plant coverage and remove the largest scope caveat in the
   project.
