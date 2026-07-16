# Phase 5 Summary — Scenario Analysis: Which Plants and Regions Break First

## What this does

Stresses the Phase 4 multi-period model (imported, not rebuilt or
re-tuned — same 102 nodes, nearest-120 candidate mine neighbourhood,
constant daily mine capacity, ₹1.5/tonne-km tariff, shortfall penalty,
normative safety floors, 58-day window, matched threshold 0.25) under 13
one-variable-at-a-time scenarios plus a two-part foresight test, to find
which plants and regions are structurally fragile and at what size of
shock they break.

**Base case verified first**: re-running the unmodified inputs through
this framework reproduces Phase 4's shipped numbers exactly — 266
shortfall-days, ₹61,750,815,846 transport cost, 0 days / 0.000% difference.
The framework changed nothing before any scenario was run.

**Structural note**: Phase 4's shortfall variables are unbounded above
zero, so no scenario here can make the LP infeasible — a shock always
shows up as more shortfall plant-days and higher transport cost, never a
solver failure. All 14 solves (base + 13 scenarios) reached `Optimal`.

## Scenario results

| Scenario | Shortfall-days | Δ vs base | Transport cost (₹ crore) |
|---|---:|---:|---:|
| Base | 266 | — | 6,175.1 |
| B1 — DIPKA outage | 286 | +20 | 6,195.7 |
| B1 — GEVRA OC outage | 272 | +6 | 6,204.4 |
| B1 — NIGAHI outage | 277 | +11 | 6,272.4 |
| B1 — JAYANT outage | 277 | +11 | 6,270.8 |
| B1 — Mohar & Moher-Amlori outage | 273 | +7 | 6,269.0 |
| B2 — 10% capacity cut | 341 | +75 | 6,023.7 |
| B2 — 20% capacity cut | 458 | +192 | 5,880.5 |
| B2 — 30% capacity cut | 590 | +324 | 5,738.6 |
| B2 — 40% capacity cut | 1,017 | +751 | 4,859.0 |
| B3 — 10% demand surge | 317 | +51 | 6,608.3 |
| B3 — 20% demand surge | 421 | +155 | 7,060.4 |
| B4 — 500 km distance cap | 1,219 | +953 | 2,238.5 |
| B4 — 800 km distance cap | 848 | +582 | 3,369.7 |

Sensitivity-adjusted (÷0.75) figures are in `scenario_summary.json` for
every scenario, carrying the same Phase 4 caveat forward.

**Read the cost column carefully**: cost *falling* under B2/B4 is not a
saving — it's undelivered coal. Less capacity or a tighter distance cap
means less tonnage physically CAN move, so transport cost (∝ tonnes ×
distance) drops mechanically while shortfall absorbs the shortfall in
coal delivered. Do not read "-40% capacity → cheaper" as good news.

## B2 breaking point: capacity cut

Deltas between consecutive cut levels: 10%→20% = +117 days, 20%→30% =
+132 days, **30%→40% = +427 days**. The increase is roughly linear from
10% to 30%, then **more than triples** between 30% and 40% — that's the
fleet's effective breaking point, not the nominal midpoint of the tested
range. Below ~30% cut the system absorbs the shock through re-routing;
beyond it, the shared regional mine pools (see Phase 4's ~60-plant
contention finding) run out of slack simultaneously across many plants at
once.

## B4: long-haul restriction confirms the Phase 3 finding directly

At **both** D=500 km and D=800 km, the exact plants Phase 3 flagged as
needing 1,000–1,470 km hauls go into severe shortfall — confirming the
expectation, no investigation needed:

| Plant | Shortfall-days at D=500km | at D=800km | Base |
|---|---:|---:|---:|
| TALWANDI SABO TPP | 41/58 | 41/58 | 0 |
| INDIRA GANDHI STPP | 35/58 | 35/58 | 0 |
| GOINDWAL SAHIB TPP | 33/58 | 33/58 | 0 |
| SURATGARH STPS + SURATGARH TPS | 32/58 | 32/58 | 0 |
| MAHATMA GANDHI TPS | 32/58 | 32/58 | 0 |
| RAJIV GANDHI TPS | 23/58 | 23/58 | 0 |

Identical at both distances — because their nearest usable mines sit at
1,000+ km, neither 500 km nor 800 km reaches them at all; there is no
partial relief between the two cap levels for this group specifically.

## Fragility ranking (Task C) — two rankings, not one

"Breaks" = matched-threshold shortfall on ≥25% of the 58 days (≥15 days),
counted across the 13 B1–B4 scenarios (the D foresight sub-solves are
excluded — they're a deeper look at one B1 scenario, not new independent
scenarios). A plant already broken in Phase 4's base case (e.g. Bellary,
Kudgi, both Tuticorin plants) will trivially "break" in nearly every
scenario too, since it never recovers — that's pre-existing failure
carrying forward, not fragility a shock caused. Two rankings separate the
two:

**Ranking 1 — total broken-in count (base case + all scenarios).**
Relabeled from an earlier draft that called this column
`chronic_broken_in` and presented it as a fragility discovery — it isn't
one, and the name was actively misleading: it counts ALL breaks,
including for plants (Bhusawal, Nasik below) that were never broken at
baseline, so "chronic" mischaracterized exactly the plants Ranking 2 is
meant to highlight:

| Plant | Scenarios broken in (of 13) | Already broken in base case? |
|---|---:|---|
| KUDGI STPP | 13 | Yes (38/58 base) |
| BELLARY TPS | 13 | Yes (56/58 base) |
| NTPL TUTICORIN TPP | 13 | Yes (51/58 base) |
| TUTICORIN (P) TPP | 13 | Yes (37/58 base) |
| TUTICORIN TPS | 13 | Yes (46/58 base) |
| AMRAVATI TPS | 8 | Yes (19/58 base) |
| PARAS TPS | 8 | Yes (16/58 base) |
| BHUSAWAL TPS | 7 | No |
| NASIK TPS | 6 | No |

**Ranking 2 — shock-induced fragility (broke in a scenario, was FINE in
the base case).** This is the real signal — the plants a planner should
actually act on, since they're not already failing:

| Plant | Scenarios broken in that it wasn't already broken in (of 13) |
|---|---:|
| BHUSAWAL TPS | 7 |
| NASIK TPS | 6 |
| NORTH CHENNAI TPS STAGE 3 | 5 |
| NORTH CHENNAI TPS STAGE 1+2 | 5 |
| SHREE SINGAJI TPP | 4 |
| SURATGARH STPS + SURATGARH TPS | 3 |
| GH TPS (LEH.MOH.) | 3 |
| SOLAPUR STPS | 3 |
| RAYALASEEMA TPS | 3 |
| GOINDWAL SAHIB TPP | 3 |

These are almost entirely **different plants** from Ranking 1's
already-broken-at-baseline rows — Kudgi, Bellary, both Tuticorin plants,
Amravati, and Paras contribute zero *shock-induced* breaks (they were
already broken, so a scenario "breaking" them again adds no new
information). Bhusawal and Nasik are the exception: they top BOTH
rankings with the identical count (7 and 6), precisely because they
weren't broken at baseline — Ranking 1's raw total and Ranking 2's
shock-induced count agree exactly for a plant with no baseline breaks.

**On corroboration — corrected framing.** All 6 of Phase 4's
matched-threshold "worse" plants do appear in Ranking 1's top-15, but this
is **not independent corroboration** — Phase 5 imports Phase 4's model
wholesale, so a plant already broken in Phase 4's base case is
mechanically still broken in every Phase 5 scenario that doesn't fix it.
Agreement here is internal consistency, not two separate analyses
converging. The genuinely independent corroboration in this project is
**Phase 3** — a different, single-period model, built and solved
separately — independently flagging the same Rajasthan/Punjab long-haul
plants that B4 reproduces above. That's two different models agreeing,
which is what corroboration actually requires.

**Geographic clustering (shock-induced fragility only)**:

| State | Total shock-induced breaks | Mean per plant | Plants in state |
|---|---:|---:|---:|
| Maharashtra | 16 | 1.33 | 12 |
| Tamil Nadu | 11 | 1.38 | 8 |
| Haryana | 10 | 2.00 | 5 |
| Punjab | 10 | 2.00 | 5 |
| Rajasthan | 9 | 1.80 | 5 |
| West Bengal | 5 | 0.38 | 13 |
| Madhya Pradesh | 5 | 0.56 | 9 |

Unlike Ranking 1 (dominated by Tamil Nadu/Karnataka's already-failing
plants — Karnataka doesn't even appear in this top 7),
shock-induced fragility is more spread out and led by **Maharashtra**
(Bhusawal, Nasik) — plants that are fine today but vulnerable to specific
shocks, not structurally broken already. Haryana, Punjab, and Rajasthan
(mean ~1.8–2.0 breaks/plant) reflect the B4 long-haul-restriction group
specifically, consistent with the Phase 3 corroboration above.

## The foresight test (Task D, corrected twice) — the value of advance warning

**Round 1 fix**: the original ANTICIPATED arm had the mine offline for all
58 days while SURPRISE only had it offline from day 30 — different outage
schedules, so the gap wasn't isolating advance warning. SURPRISE's first
29 days were also solved on a truncated 29-day horizon, adding an
end-of-horizon artifact unrelated to the outage. Fixed: both arms now
share the *identical* outage schedule (target mine offline days 30–58
only) and differ only in information — ANTICIPATED is a single joint
58-day solve with time-varying capacity (known from day 1); SURPRISE
reads days 1–29 directly from the real Phase 4 base case (no truncated
re-solve), fixes day-29 stocks, then re-solves days 30–58 with the mine
offline. That fix alone produced a **−1 shortfall-day** "value of
warning" — which read as "advance warning has no value, maybe slightly
negative."

**Round 2 fix**: shortfall-DAYS is a threshold-COUNT proxy, not the LP's
actual objective, and it can move non-monotonically even when advance
warning is strictly beneficial. There is a hard mathematical guarantee
more trustworthy than the days-count: SURPRISE's day-1–29 decisions are
feasible for ANTICIPATED's problem too (ANTICIPATED could always choose
to act as if it didn't know), so **ANTICIPATED's objective must be ≤
SURPRISE's objective** — the value of information cannot be negative.
Reporting the objective directly (plus shortfall tonnes and transport
cost separately) confirms this and reveals what was actually happening:

| Metric | ANTICIPATED | SURPRISE | Value of warning |
|---|---:|---:|---:|
| Objective (₹) | 12,828,170,576,866 | 12,828,170,777,640 | **+₹200,773** (correctly ≥0, but see caveat below) |
| Shortfall tonnes | 392,878,670 | 392,878,670 | ≈0 (unchanged) |
| Transport cost (₹) | 61,774,630,823 | 61,774,840,499 | **+₹209,676** |
| Shortfall-days (proxy) | 267 | 266 | −1 (non-monotonic proxy artifact) |

**Caveat: ₹200,773 is not a reliable figure, only its sign is.** It's a
relative difference of **~1.57×10⁻⁸** against a ₹12.8 trillion objective —
several orders of magnitude below CBC's own solver tolerance at this
problem scale (720K+ variables), i.e. well within numerical noise. The
theoretical argument (SURPRISE's day-1–29 decisions are feasible for
ANTICIPATED's problem, so ANTICIPATED's objective cannot exceed
SURPRISE's) guarantees the *sign* is correct — it does not guarantee
₹200,773 is a real, distinguishable-from-zero economic quantity. The
honest conclusion is **advance warning has no measurable value for DIPKA
specifically** — not "advance warning is worth ₹200,773," and not
"advance warning is worth some small percentage of the outage's cost."
That framing (an earlier draft of this section) should be discarded along
with it.

**The real, reliably-sized finding is the outage's own cost, not the
value of warning about it.** Isolating DIPKA's pure removal cost —
comparing SURPRISE's days-30–58 window against the BASE case's own
days-30–58 window (DIPKA available), with no foresight/warning question
involved at all, so no solver-noise concern applies:

| Metric, days 30–58 only | BASE (DIPKA available) | SURPRISE (DIPKA offline) | Cost of the outage |
|---|---:|---:|---:|
| Transport cost (₹) | 28,238,125,273 | 28,262,149,926 | **+₹24,024,653 (~₹2.4 crore)** |
| Shortfall tonnes | 162,849,556 | 162,849,556 | ≈0 (unchanged) |

**So the outage is nearly free in shortfall-days (consistent with the −1
figure) but genuinely expensive in rupees (~₹2.4 crore)** — a difference
five orders of magnitude larger than the solver-noise-level "value of
warning" above, and a real, distinguishable result. DIPKA's tonnage gets
fully absorbed by rerouting to farther mines rather than left undelivered,
whether or not the LP saw the outage coming. The correct summary is: the
~₹2.4 crore cost of the DIPKA outage is genuine and unavoidable, distinct
from advance warning, which has no measurable value for this mine. Both
the round-1 figure (28 shortfall-days) and round-2's first pass (−1
shortfall-day) were artifacts of using a threshold-count proxy instead of
the LP's actual cost objective; the ₹200,773 objective gap from round-2's
second pass is itself an artifact of solver-scale noise, not a smaller
but real number. Only the ~₹2.4 crore outage-cost figure should be quoted
as a finding.

## 4 decision-relevant insights

1. **Under a 30% fleet-wide capacity cut, shortfall roughly doubles (266
   → 590 days); under 40% it nearly quadruples (→ 1,017 days).** The
   system has real but limited slack — a monsoon-season disruption beyond
   ~30% would push the fleet into a materially different, much worse
   regime, not a proportionally worse one.
2. **Rajasthan/Punjab plants (Talwandi Sabo, Suratgarh, Indira Gandhi,
   Mahatma Gandhi, Goindwal Sahib, Rajiv Gandhi) need genuine long-haul
   rail capability to function at all** — capping candidate mines at even
   800 km puts them at 23–41 shortfall-days out of 58. Any rail-capacity
   or freight-priority planning for these six plants specifically should
   assume 1,000+ km hauls as a baseline requirement, not an inefficiency
   to design out.
3. **Bhusawal TPS and Nasik TPS are the top shock-induced fragility
   cases** — fine in the base case, but broke in 7 and 6 of 13 scenarios
   respectively. Unlike Kudgi/Bellary/Tuticorin (already failing today,
   so no intervention targeted at "fragility" helps them specifically —
   they need a fix to their baseline situation, not shock-preparedness),
   these are the plants where shock-preparedness investment (buffer stock,
   secondary linkages) would have the most marginal value, because they
   are not already lost causes.
4. **A single major mine outage costs real money even when it costs no
   shortfall-days — and for DIPKA specifically, advance warning has no
   measurable value.** DIPKA going offline for 29 days costs ~₹2.4 crore
   in rerouting to farther mines while leaving delivered tonnage
   essentially unchanged — the damage shows up entirely as cost, not
   stockouts, and it is unavoidable regardless of warning: the "value of
   warning" computed for this mine (~₹200,773) is a ~1.57×10⁻⁸ relative
   difference against a ₹12.8 trillion objective, indistinguishable from
   CBC's own solver noise, not a real economic saving. Before assuming an
   early-warning system has value, that value needs to be measured in
   rupees per mine at a magnitude clearly above solver tolerance, not
   assumed from a shortfall-day count or a tiny objective gap — a
   different, more capacity-constrained mine could still show a
   materially larger and genuinely measurable warning value.

## Limitations

- **Everything inherited from Phase 4**: perfect foresight (partially
  quantified above via the foresight test, but only for ONE scenario —
  the other 14 solves in this analysis still assume full clairvoyance of
  the shock itself), no transit lag, constant daily mine capacity,
  placeholder tariff (₹1.5/tonne-km) and shortfall penalty
  (₹32,494.50/tonne), 102/138 plant scope, straight-line×1.35 distance
  approximation, nearest-120 mine neighbourhood, and the ÷0.75
  sensitivity-adjustment caveat on matched shortfall-day counts (CEA's
  real critical-stock rule isn't fully reconstructable from stock levels
  alone — see Phase 4).
- **Scenarios are ILLUSTRATIVE, not probabilistic.** No likelihood is
  attached to any of them. "Plant X breaks under a 30% capacity cut" is a
  statement about model sensitivity to an exogenously-chosen shock size,
  not a forecast that plant X will break.
- **Constant daily mine capacity makes the monsoon proxy (B2) crude.**
  Real Indian monsoon-season coal production disruption is seasonal,
  regionally uneven, and concentrated in certain weeks (roughly
  July–September) — not a flat percentage cut applied uniformly across
  all 58 days and all mines nationwide.
- **B2/B3 still assume perfect foresight of the shock itself** — the LP
  "knows" about the capacity cut or demand surge from day 1 in every
  scenario except the Task D foresight test, and that test only covers
  one specific mine outage, not a cut or surge scenario.
- **Falling transport cost under B2/B4 is not a saving** — see the
  scenario table note above; it reflects undelivered coal, not efficiency.

## Deliverables

- `src/phase5_scenarios.py` — the scenario framework, runnable standalone (imports Phase 4, does not modify it)
- `notebooks/05_scenarios.ipynb` — scenario comparison chart, fragility view, foresight-test result
- `data/processed/scenario_results.csv` — 1,428 rows: one per (scenario, plant), shortfall days, cost, delta vs base
- `data/processed/scenario_summary.json` — headline numbers, fragility ranking, foresight-test result
