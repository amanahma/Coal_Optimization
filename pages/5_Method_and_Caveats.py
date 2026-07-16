"""Method & Caveats - phase-by-phase method, validation history, and the
full consolidated limitations list."""

import streamlit as st

import app_utils as au

st.set_page_config(page_title="Method & Caveats", page_icon="📋", layout="wide")
st.title("📋 Method & caveats")

st.header("Method, phase by phase")
st.markdown(
    """
- **Phase 1 — Parsing.** CEA publishes daily coal-stock reports in two different
  spreadsheet layouts depending on date; a header-detecting parser handles both and
  produces one long-format panel (11,015 rows, 191 plants, 58 days).
- **Phase 2 — Cleaning & naive baseline.** Filters to rail-fed plants only, fixes
  state-name data-quality issues, and computes a naive "every plant sources 100% from
  its nearest mine" baseline cost — the number Phase 3 is measured against.
- **Phase 3 — Single-period transportation LP.** For one representative day, assigns
  coal tonnage mine→plant to minimize transport cost subject to plant demand and mine
  capacity. Required widening the candidate mine list from a naive nearest-12 to an
  empirically-validated nearest-120 to reach feasibility.
- **Phase 4 — Multi-period inventory LP.** Extends Phase 3 across all 58 days with a
  stock-balance recursion and a soft (never-infeasible) safety-stock constraint, then
  compares the simulated trajectory against what actually happened.
- **Phase 5 — Scenario analysis.** Stress-tests the Phase 4 model — mine outages,
  fleet-wide capacity cuts, demand surges, long-haul restrictions — one variable at a
  time, plus a foresight test isolating the value of advance warning from the cost of
  the disruption itself.

Full mathematical formulation (decision variables, constraints, problem size, every
parameter's value and provenance) is in `docs/formulation.md` in the repository.
"""
)

st.divider()

st.header("Validation and self-correction")
st.markdown(
    "Every phase's output was checked against raw data rather than trusted from a "
    "summary. Four errors were caught that way — each one would have changed a "
    "conclusion if it had shipped uncaught."
)

with st.container(border=True):
    st.subheader("1 — State mis-tagging (Phase 2)")
    st.markdown(
        "~63% of rows on 53 of 58 dates carried the wrong state — a section-header "
        "carry-forward bug in the source reports — making West Bengal appear to "
        "consume roughly 7× its real volume. Caught during EDA. True per-plant states "
        "were recovered from the 5 dates that parsed cleanly; 3 plants with no clean "
        "date were marked \"Unknown\" rather than guessed."
    )

with st.container(border=True):
    st.subheader("2 — Threshold mismatch (Phase 4) — the headline was backwards")
    st.markdown(
        "The model's shortfall flag fired below 100% of the normative floor, while "
        "CEA's real `is_critical` flag fires near 25%. Compared directly, optimization "
        "looked ~4× *worse* than reality. At a matched threshold it is ~44% *better*. "
        "A related \"85 plants get worse\" finding collapsed to 6."
    )

with st.container(border=True):
    st.subheader("3 — Confounded foresight test (Phase 5)")
    st.markdown(
        "The first version compared arms with different outage durations and a "
        "truncated planning horizon, reporting a 28-day value of advance warning. "
        "Rebuilt with identical outage schedules, it returned −1 day — which itself "
        "proved the metric was wrong, since value of information cannot be negative. "
        "Re-measured on the LP's actual objective, the value is indistinguishable "
        "from solver noise, while the outage itself costs ~₹2.4 crore."
    )

with st.container(border=True):
    st.subheader("4 — Fragility ranking measuring the wrong thing (Phase 5)")
    st.markdown(
        "The first ranking was dominated by plants already broken at baseline — they "
        "broke in 13/13 scenarios because they also broke in 0/13. Separating "
        "shock-induced fragility (fine at baseline, broken under stress) surfaced a "
        "different and far more actionable set of plants — see the Scenarios page."
    )

st.divider()

st.header("Limitations")
st.caption("Ordered roughly by how much each would change the conclusions if relaxed.")

limitations = [
    ("1. Perfect foresight", "The multi-period LP (Phases 4-5) knows all 58 days of demand "
     "before deciding day-1 shipments. Every headline shortfall-reduction number is an "
     "idealized upper bound on what optimization could achieve with clairvoyance, not an "
     "operationally achievable target under real forecast uncertainty."),
    ("2. No transit lag", "Coal is modeled as arriving the same day it's shipped. Real rail "
     "transit takes days, which would tighten the effective planning horizon and likely "
     "reduce the achievable benefit."),
    ("3. Constant daily mine capacity", "Annual production ÷ 365, held fixed across all 58 "
     "days. Real mines don't produce uniformly day-to-day, and this specifically makes the "
     "Phase 5 monsoon-cut scenario a crude, flat-percentage proxy for what's actually a "
     "seasonal, regionally uneven disruption."),
    ("4. Placeholder tariff and shortfall penalty", "₹1.5/tonne-km tariff and "
     "₹32,494.50/tonne shortfall penalty (50× average transport cost/tonne) — neither is a "
     "sourced real number; every rupee figure in this project scales with these two "
     "assumptions."),
    ("5. Straight-line distance × 1.35 circuity factor", "Not actual rail route distances "
     "or real freight corridors."),
    ("6. 102-103 of 138 rail-fed plants", "The 31 plants without a WRI coordinate match "
     "(mostly commissioned after the ~2021 WRI snapshot) are excluded entirely, not modeled "
     "as unconstrained."),
    ("7. Uniform nearest-120 candidate mine neighbourhood", "Empirically validated in Phase "
     "3 (narrower lists left several plants structurally unreachable) but still a modeling "
     "restriction, not literal full access to every mine in India."),
    ("8. The matched shortfall threshold (0.25) mixes two scales", "Calibrated on CEA's own "
     "published stock-adequacy percentage, but applied to this pipeline's *recomputed* "
     "stock ratio — two scales shown to diverge (mean |difference| 0.013 before a "
     "mid-window normative-stock revision, 0.120 after). The 0.25 threshold is not "
     "simultaneously \"derived from our data\" and \"identical to CEA's rule.\" The practical "
     "effect is small (264 vs. 266 shortfall-days of 5,916) but the distinction matters for "
     "how the threshold should be described. See the threshold slider on the Model Results "
     "page to explore this directly."),
    ("9. Scenarios are illustrative, not probabilistic", "No likelihood is attached to any "
     "of them. \"Plants X/Y/Z go critical under a 30% capacity cut\" is a statement about "
     "model sensitivity to an exogenously-chosen shock size, not a forecast that it will "
     "happen."),
]

for title, text in limitations:
    with st.expander(title, expanded=(title.startswith("1."))):
        st.markdown(text)

st.divider()
st.header("What I'd do next")
st.markdown(
    """
1. **Add transit lag** — even a fixed 1-2 day rail transit assumption would materially
   change the achievable pre-positioning window.
2. **Replace perfect foresight with stochastic or rolling-horizon demand** — solve
   day-by-day against a forecast (with uncertainty), not against the realized future.
3. **Source real freight tariffs and a real shortfall/stockout cost**, replacing the
   ₹1.5/tonne-km and ₹32,494.50/tonne placeholders.
4. **Extend to the 31 unmatched plants** by geocoding them directly, rather than
   relying on the ~2021 WRI snapshot.
"""
)
