# Mathematical Formulation

Both models are continuous linear programs (no integer variables), solved
with CBC via PuLP. Phase 4 imports and reuses Phase 3's demand-node set
and candidate-mine structure exactly — it is a genuine multi-period
extension of Phase 3, not a separately-tuned model. Phase 5 imports and
reuses Phase 4's model unmodified, varying exactly one input per scenario.

## Phase 3 — single-period transportation LP

**Index sets**
- $P$ — demand nodes (103 rail-fed plants with a confirmed WRI coordinate
  match; a handful of CEA-reported units at the same physical station,
  e.g. multiple Chhabra phases, are collapsed into one node)
- $M$ — mines (455 unique mines appearing in any plant's candidate list)
- $A \subseteq P \times M$ — candidate (plant, mine) pairs: for each
  plant, the nearest 120 mines by approximate rail distance (12,342 pairs
  total; see "Why nearest-120" below)

**Decision variables**
- $x_{p,m} \geq 0$ for $(p,m) \in A$ — tonnes shipped from mine $m$ to
  plant $p$ on the representative day

**Parameters**
- $d_{p,m}$ — approximate rail distance (km) for $(p,m) \in A$
- $\tau$ — tariff, ₹1.5 per tonne-km (placeholder)
- $\text{demand}_p$ — plant $p$'s average daily consumption over the
  58-day window (tonnes)
- $\text{cap}_m$ — mine $m$'s daily capacity (tonnes) = annual production
  (MT, 2019-2020) × 1,000,000 ÷ 365

**Objective**

$$\min \sum_{(p,m) \in A} \tau \, d_{p,m} \, x_{p,m}$$

**Constraints**

$$\sum_{m:(p,m)\in A} x_{p,m} \geq \text{demand}_p \qquad \forall p \in P \quad \text{(demand)}$$

$$\sum_{p:(p,m)\in A} x_{p,m} \leq \text{cap}_m \qquad \forall m \in M \quad \text{(mine capacity)}$$

**Why nearest-120**: a naive nearest-12 candidate list (one per plant)
left the model infeasible — several plants (notably in Rajasthan/Punjab,
which have no local coalfield) had no feasible way to meet demand from
only 12 nearby mines. Nearest-120 was the smallest uniform candidate-list
size found, by direct search, to restore feasibility for every plant
simultaneously; it is an empirical result, not a round-number guess.

**Problem size**: 12,342 continuous variables, 103 demand constraints +
455 capacity constraints = 558 constraints. Solve time was not separately
logged for Phase 3 (CBC's own console output confirms completion, but no
`solve_time` value was persisted to a file) — the single-day problem is
roughly 1.7% of Phase 4's variable count and solves well under Phase 4's
measured ~27 seconds.

## Phase 4 — multi-period inventory-transportation LP

Extends Phase 3 across all 58 days of the window with a stock-balance
recursion per node and a soft safety-stock constraint.

**Index sets**
- $P$ — 102 demand nodes (Phase 3's 103, minus BUTIBORI TPP, which has
  data on only 5 of 58 days in the raw panel — a Phase 1 parsing gap, not
  excluded for modeling convenience)
- $M$, $A$ — same as Phase 3 (12,222 candidate pairs for the 102-node set)
- $T = \{1, \dots, 58\}$ — days

**Decision variables**
- $x_{p,m,t} \geq 0$ for $(p,m) \in A,\ t \in T$ — tonnes shipped, per day
- $s_{p,t}$ — simulated stock at node $p$, end of day $t$ (a **free**
  variable, not bounded at zero — see below)
- $u_{p,t} \geq 0$ — shortfall at node $p$, day $t$ (tonnes below the
  safety floor)

**Parameters**
- $c_{p,t}$ — plant $p$'s **actual historical consumption** on day $t$
  (tonnes; exogenous, not a decision)
- $s_{p,0}$ — plant $p$'s actual stock on day 1 of the window (tonnes)
- $F_p$ — safety floor (tonnes) = (CEA normative stock-days for $p$,
  modal value over the window) × (average daily requirement, tonnes)
- $\pi$ — shortfall penalty, ₹32,494.50 per tonne (placeholder: 50× Phase
  3's average realized cost per tonne, ₹649.89 — chosen so the solver
  avoids shortfall whenever any physically feasible shipment exists)
- $\tau$, $d_{p,m}$, $\text{cap}_m$ — same as Phase 3, with $\text{cap}_m$
  held **constant across all 58 days**

**Objective**

$$\min \sum_{(p,m)\in A,\, t\in T} \tau\, d_{p,m}\, x_{p,m,t} \;+\; \sum_{p\in P,\, t\in T} \pi\, u_{p,t}$$

**Constraints**

Stock-balance recursion (no transit lag — shipments arrive the same day):

$$s_{p,t} = s_{p,t-1} + \sum_{m:(p,m)\in A} x_{p,m,t} - c_{p,t} \qquad \forall p\in P,\ t\in T$$

Safety floor, soft (shortfall absorbs any gap):

$$s_{p,t} + u_{p,t} \geq F_p \qquad \forall p\in P,\ t\in T$$

Mine capacity, per day independently (no cross-day stockpiling of unused capacity):

$$\sum_{p:(p,m)\in A} x_{p,m,t} \leq \text{cap}_m \qquad \forall m\in M,\ t\in T$$

**Why $s_{p,t}$ is a free variable, and why shortfall is soft, not hard**:
$s_{p,t}$ has no lower bound in the model. Physical non-negativity is
represented *through* $u_{p,t}$, not as a separate hard constraint:
because $F_p > 0$ and $u_{p,t}$ is unbounded above, the floor constraint
is satisfiable for *any* value of $s_{p,t}$, however low, simply by
letting $u_{p,t}$ grow. This is a deliberate modeling choice, not an
oversight: it guarantees **the model can never be infeasible**, so every
Phase 5 scenario — a mine outage, a capacity cut, a demand surge — shows
up as a change in $u_{p,t}$ (more shortfall) and in the objective (higher
cost), never as a solver failure. A day where $s_{p,t}$ comes out negative
should be read as "shortfall that day exceeds the full safety floor," a
more severe case than merely dipping below it, not a literal negative
physical stockpile.

**Problem size**: 708,876 shipment variables + 5,916 stock variables +
5,916 shortfall variables = 720,708 variables; 38,222 constraints. Solved
to `Optimal` in ~27 seconds (26.9s in the run recorded in
`data/processed/phase4_metrics.json`; Phase 5's independent re-solves of
the identical base case ranged 23-31s, consistent run to run).

## Phase 5 — scenario framework

Reuses Phase 4's `build_and_solve` unmodified for 13 of its 15 total
solves (one per scenario); the Task-D foresight test required one new
function, `build_and_solve_time_varying_capacity`, which is identical to
Phase 4's LP except that a single named mine's $\text{cap}_m$ can be
zero only from a specified day index onward within the same joint solve
(Phase 4's own formulation only supports a capacity constant across the
full window). With no time-varying mine specified, it reproduces Phase
4's formulation exactly.

**Scenario mechanics** (each varies exactly one input against the
unmodified Phase 4 base case):
- **B1** (5 solves): $\text{cap}_m \to 0$ for one mine, all 58 days
- **B2** (4 solves): $\text{cap}_m \to (1-x)\,\text{cap}_m\ \forall m$, for
  $x \in \{10\%, 20\%, 30\%, 40\%\}$
- **B3** (2 solves): $c_{p,t} \to (1+y)\,c_{p,t}\ \forall p,t$, for
  $y \in \{10\%, 20\%\}$
- **B4** (2 solves): $A \to \{(p,m)\in A : d_{p,m} \leq D\}$, for
  $D \in \{500\text{km}, 800\text{km}\}$
- **D** (2 solves): the time-varying-capacity solve (ANTICIPATED) plus one
  29-day re-solve (SURPRISE part 2, starting from the base case's actual
  day-29 stock, read from its saved solution — not re-solved)

**Problem size per solve**: same order as Phase 4 (B1-B3 identical size;
B4 smaller, since $A$ shrinks — 500km cap: 6,723 pairs, 401,766 total
variables; 800km cap: 9,050 pairs, 536,732 total variables). Total wall
time across all 16 solves (base + 13 scenarios + 2 foresight): roughly
15-20 minutes.

## Parameters: value and provenance

| Parameter | Value | Provenance |
|---|---|---|
| Tariff $\tau$ | ₹1.5 / tonne-km | **Placeholder** — not a sourced real freight rate |
| Shortfall penalty $\pi$ | ₹32,494.50 / tonne | **Placeholder** — set as 50× Phase 3's realized avg cost/tonne (₹649.89), a modeling choice to strongly discourage shortfall, not a real cost |
| Rail circuity factor | straight-line km × 1.35 | **Derived** approximation, not real route distances |
| Mine daily capacity | annual production (MT) × 1,000,000 ÷ 365 | **Derived** from measured 2019-2020 production; the uniform-daily-rate assumption itself is a simplification |
| Safety floor $F_p$ | normative days (modal, per plant) × avg daily requirement | **Derived** from measured CEA report fields (`extract_normative_stock_days.py`) |
| Candidate neighbourhood | nearest-120 mines per plant | **Derived**, empirically validated (see "Why nearest-120" above) |
| Matched shortfall threshold | 0.25 (ratio of stock to safety floor) | **Derived**: calibrated by maximizing agreement with CEA's own published stock-adequacy percentage (Youden's J), and corroborated by — but not identical in scale to — CEA's official published definition ("critical" = actual stock < 25% of normative). Applied to this pipeline's own recomputed stock ratio, which is a related but distinct number from CEA's published figure (mean absolute difference 0.013 before a mid-window normative revision, 0.120 after) — see README limitation 8. |
| Threshold sensitivity | 0.75 | **Measured**: fraction of real historical critical days the 0.25 threshold correctly flags, on this dataset |
| Initial stock $s_{p,0}$, consumption $c_{p,t}$ | — | **Measured**, directly from the CEA daily reports |
