# Rolling plans, hard budgets and individual schedules

This specification defines proposed work for three extensions. The application continues to support anonymous role-capacity planning and conditional station evaluation. The examples below are independent arithmetic and finite enumeration checks for future implementations. The current application has no rolling commitment solver, global hard labor budget, or named employee assignment.

## Current solver and storage boundary

The basic engine enumerates contiguous, single-role, single-location shifts that fit the operating grid. Paid preparation and cleanup can lie outside active coverage. The sparse SciPy/HiGHS MILP first minimizes scaled weighted coverage shortages and then minimizes modeled wages while holding the first objective at its optimum. Per-bucket role maximums are hard upper bounds. Ordinary, fixed-window and continuity coverage floors currently admit shortage variables. Selected shifts are verified against hard caps, wages and the shortage objective. [Production optimizer](../../src/staffing_optimizer.py) · [Exact oracle and named availability counterexample](../../tests/test_optimizer_oracle.py)

The operational planner invokes the optimizer independently by operating period. For each station, it simulates tested constant server counts and uses the least passing count as a staffing floor. If none passes, the largest tested count contributes a fallback floor and a failed-target flag. The simulator later checks the selected capacity trace. That workflow identifies modeled service failures after planning and can still return the noncompliant plan for comparison. A requirement to enforce a hard service target needs stronger feasibility semantics. [Operational staffing integration](../../docs/operational-inference/07_STAFFING_INTEGRATION.md) · [Plan compilation](../../src/planning_engine/period_plan.py) · [Queue scenario and recheck code](../../src/planning_engine/operational_inference.py)

The new canonical basic input freezes an approved dataset, mapping, observed history, calendar-bearing configuration and forecast settings. Version identifiers and fingerprints enter basic run provenance. Existing run manifests also have a parent ID. A parent field by itself says nothing about protected shifts or how the comparison dates align. In particular, the basic request-deduplication key currently does not include its parent ID. Rolling-plan uniqueness needs the parent and explicit commitment revision as part of the scoped computation key. [Approved inputs](../../backend/canonical_inputs.py) · [Run manifest and request key](../../backend/planning_runs.py)

## Rolling-horizon contract

Keep source observations, forecasts, proposed shifts and approved commitments distinct. Each revision should save these items atomically within the owning workspace.

| Record | Required fields and meaning |
| --- | --- |
| Decision | Workspace, planning input ID and fingerprint, parent run, decision cutoff in UTC, site calendar and timezone, desired horizon and refresh cadence, model settings, changed assumptions and creator |
| Observation snapshot | Source hash and revision, event times and ingestion or revision times, units, site/bucket keys, completed observation windows, explicit zero evidence, and the exact eligible history at the decision cutoff |
| Protected commitments | Immutable approval ledger revision, stable shift or roster identifiers, location/role, active and paid endpoints, rates, headcounts, affected accounting periods, protected-until time, and approving decision |
| Edit policy | Authorized editable future scope, protection duration, locked exceptions, replan frequency, schedule-change preferences, explicit soft penalties, and policy version |
| Result | New immutable run, aligned parent/new input versions, matched interval metrics, appended or removed scope, no-solution reasons, and actual accepted shift differences |

For each proposed replan, select one authorized parent and expected commitment revision. Include fully completed operating interval observations with a recorded version available at the decision cutoff. An interval requires supported capture and an end at or before the cutoff. Preserve approved shifts as fixed decisions or immutable capacity contributions with their full paid cost. For any editable shift that overlaps a protected period, enforce the prescribed commitment exactly or exclude the conflicting candidate. Reject impossible calendar changes or a cap below protected cost and identify the affected commitments. Validate source and approval revisions again before writing the new run.

Compute a wage and coverage delta over the intersection of the same calendar keys, locations, roles and meanings. Report appended and removed periods separately. When a paid shift crosses the comparison boundary, allocate its paid minutes according to the recorded budget convention. Retain the baseline, including its original model and data cutoffs. A replacement or correction creates a new approved input and a new run. For example, a protected Tuesday remains $20, editable Wednesday moves from $40 to $50, and appended Thursday costs $30. The matched wage delta is +$10 and appended modeled wages are $30. The $40 total difference includes the extra date.

### Booking snapshots and forecast semantics

At the decision cutoff, deduplicate bookings by workspace-scoped source ID, keep the latest status visible at that time, and propagate cancellations, modifications and attendance uncertainty explicitly. A separate outcome ledger supplies eventual attendance. For a future interval, a model trained to forecast remaining arrivals conditional on past decision snapshots can be added to already known expected attendance. The two quantities must use identical units and target intervals. A total-demand forecast already includes bookings in its target. In a toy interval with seven known attendees and five further arrivals, the coherent total is 12. Adding seven again to a total forecast of 12 produces the double-counted value 19.

Avoid adding separately forecast percentiles to obtain a pooled risk forecast. Generate joint conditional outcomes or explicitly state a simpler conservative policy and test its calibration. If historical booking snapshots by decision offset are unavailable, continue the total-demand forecast or label a separate manual scenario. An after-the-fact appointment ledger does not reconstruct what the manager knew earlier.

Acceptance should cover immutable saved runs after restart, stale-source and commitment-revision rejection, cross-timezone date boundaries, simultaneous approval races, fully locked and editable shifts, date-varying wage rates, matched versus appended metrics, partly paid shifts at boundaries and booking/cancellation snapshots. For replay evaluation reconstruct decisions from observation revisions the system could see at the time, and use separately kept eventual outcomes for scoring.

## Hard budgets and service requirements

Let $x_j$ be the existing nonnegative integer number of workers on candidate shift $j$. Let $m_j$ be each worker's paid minutes allocated to the approved budget scope and $r_j$ the wage in integer minor currency units per hour. Record the currency and rounding convention before calculating. Under exact pro-rata allocation with no individual-shift rounding, the shared budget equation is

$$
\sum_j r_j m_j x_j + C_{\text{locked}} \le 60 B,
$$

where $B$ is the approved cap in minor currency units and $C_{\text{locked}}$ is the exact committed amount scaled by 60 to match the integer coefficients. Count a protected shift either as a fixed decision or as a locked cost contribution. This permits integer verification before presenting rounded formatted currency. A rate of $19.25/h for 30 minutes incurs exactly $9.625 under the stated convention. The shift is over a $9.62 cap, and within a $9.63 cap. Payroll conventions with per-shift rounding need explicitly compiled coefficients and independent checks.

Put this constraint in every lexicographic solve. For approved hard coverage rows, require $A_i x \ge d_i$ with slack fixed to zero. Keep shortage terms only for rows the reviewer classified as soft. Solve for feasibility, then minimize weighted permitted shortages and estimated wages under the same hard rows. Confirmed unsupported budget or service terms should continue to block canonical-input approval until a solver actually enforces them. A weekly cap over multiple operational periods needs a coupled optimization or mathematically equivalent shared-budget allocation with proven bounds. Solving each period independently cannot enforce a shared cap. [Existing canonical requirement checks](../../backend/canonical_inputs.py)

A finite service-policy implementation can enumerate station capacity profiles across the modeled horizon. Freeze arrivals, duration assumptions, carry boundaries, scenario seeds, metric definitions and censoring rules. Qualify each profile on the recorded service criterion. For a dedicated station $s$, choose a qualifying profile $p$ with binary $z_{sp}$ and enforce

$$
\sum_{p \in P_s^{\mathrm{qualified}}} z_{sp}=1,\qquad
\mathrm{capacity}_{st}(x)=\sum_p k_{spt} z_{sp}.
$$

Here $k_{spt}$ is the required server count in interval $t$. Exact linkage keeps the scheduled trace and tested profile consistent. A later implementation may allow excess capacity under a proven monotonicity condition for the same service model. Shared resources need explicit concurrent station assignment so one person cannot satisfy two simultaneous service tasks. Preserve the solver's service assumptions in the result and validate the selected profile with a separate fixed evaluation bank where stochastic service claims are needed. If the feasible profile set is incomplete, report infeasibility within the tested design space. A queue estimate remains conditional on the stated arrivals, service, carry, and stop-at-close behavior. [Queue semantics](../../docs/operational-inference/06_QUEUE_MODELING.md)

The local status contract should distinguish a verified optimum, a feasible incumbent with bound and remaining gap, a proved infeasible scoped model, an input or modeling blocker, and a limit with no feasible incumbent. Report which approved constraints and input revision were tested. An independently solved minimum-compliant budget or permitted alternate service target can inform the manager, with a separate run ID and the changed constraint clearly labeled. No automatically relaxed plan qualifies as compliant. Compare nondominated alternatives on the same dates, staffing scopes, service definition and accounting basis. Break-even analysis requires measured incremental volume and contribution per unit under explicit assumptions. Distinguish modeled wage expense, other authorized employment costs, actual payroll and realized savings.

## Individual employee scheduling specification

Retain the current role-capacity workflow as a first-class mode. Add a separate roster mode using approved employee policy and eligibility versions. An aggregate schedule can serve as a comparison or lower-cost bound under aligned assumptions. It can also be a target for an assignment feasibility check. When an aggregate plan has no legal assignment, optimize the named shifts on the allowed scope and compare separately.

### Input and persistence

| Input | Required policy and representation |
| --- | --- |
| Employee and rate | Workspace-scoped persistent pseudonymous key, employment group where required for a stated rule, effective dates, approved compensation in minor units, and separate restricted display-name mapping |
| Location and skills | Allowed sites, roles or required skills, validity and expiry dates, one approved travel matrix with declared transfer times, and required role/skill coverage |
| Availability | Timezone-aware half-open availability intervals, approved leave, recurring windows and exceptions, with an explicit distinction between unavailable and unknown |
| Rules | Minimum/maximum shift length, start grid, paid preparation/cleanup, breaks and whether each is paid, paid weekly maximums, minimum rest, overtime eligibility and thresholds, and limits across workweek boundaries |
| Objectives | Hard versus soft labels, approved preferences and fairness measures, objective ordering and units, published prior shifts and protected revision |
| Provenance | Canonical planning input, approved people/rule revisions, solver and cutoff, scope, candidate statistics, feasibility proof or bounds, and output/run fingerprint |

Each unit of employee data needs workspace authorization. Keep display identifiers out of model prompts, general telemetry and aggregate comparison artifacts. Apply the same authorization to roster views and downloads. Validate policy inputs before generating candidates, and treat undefined policy or incomplete prior-hours context as a blocker for rules that depend on them.

### Formulation and rollout

Build candidate paid shifts that fit the employee's approved availability, eligible fixed role and location, shift duration, active placement, and permitted paid or unpaid break pattern. For each eligible employee–shift pair use a binary variable $x_{ej}$. Coverage uses only active, qualified shift intervals. Paid time during an authorized break can incur wages without contributing coverage. Enforce per-employee overlap with one assignment at any paid instant. Add pairwise incompatibilities for minimum rest and paid travel between sites. Account for inherited commitments and weekly hours using the union of locked and editable decisions. Where overtime is supported, compute paid minutes beyond the approved regular threshold at the applicable incremental rate, with explicit weekly scope and prior paid hours. A worker qualified for two roles can count for one simultaneous ordinary assignment. Compatible fixed-window floors can reuse the same active headcount when their declared semantics permit it.

Start with one location, a finite horizon, fixed-role shifts, approved availability, nonoverlap, regular wages and hard hour limits, including previously locked commitments. Conflicting requirements should return a located violation and readiness step. Introduce break variants, rest and multi-site constraints only as their individual oracle fixtures pass. Employee preferences and fairness can enter as explicitly approved soft penalties after hard feasibility. Evaluate required data, solve time, variables, constraint count and gap before extending horizon or candidate patterns. Both a sparse MILP and a separate integer scheduling model are candidates for timed comparison with independent validation. A heuristic roster should carry its feasibility checks and bounds as available.

An exhaustive independent oracle for tiny rosters can enumerate one or more candidate patterns per employee and directly evaluate time, role, break, travel, overtime and cost constraints. Include a fixed one-hour shift with two employees each available for a different half hour. Anonymous capacity covers two buckets at $10 while named feasibility yields zero coverable buckets and two worker-interval shortages if those gaps are authorized. Also test overlapping simultaneous roles for one qualified worker, a shift crossing a workweek transition, stale availability on commit, and preferences that conflict with hard rest. Score named results in terms of actual assigned people and modeled wages, separately from demand or anonymous capacity.

## Independent specification checks

| Synthetic check | Expected result verified independently |
| --- | --- |
| Two disjoint periods require one $60 paid shift each. Combined cap is $100. | Hard coverage and budget are jointly infeasible. With authorized shortage weights 2 and 1, the best budget-feasible alternative covers the first period for $60 and leaves weight 1. |
| Six customers arrive together with 120 seconds of service. Staff cost $15 each for the one-hour scope. Requirement allows no wait strictly greater than 120 seconds. | One, two and three servers give mean waits of 300, 120 and 60 seconds and exceedance counts of four, two and zero. The cheapest qualifying profile is $45. A $40 cap is infeasible among the three tested profiles. |
| Parent and child share a $20 protected Tuesday. Wednesday wages change from $40 to $50, and Thursday contributes $30. | The matched-date change is +$10 and appended scope is $30. |
| Seven confirmed bookings and five further arrivals. | The observed and forecast components produce 12, while adding known bookings twice produces 19. |
| Two eligible people cover disjoint half hours of a mandatory one-hour shift. | The two role slots are coverable under anonymous pooled capacity, and the first named case cannot assign anyone to the required shift. |

The sprint evidence includes the standalone standard-library check and its JSON output. The fresh inherited optimizer and operational tests passed 84 cases in 6.10 seconds. They include the 48 seeded optimizer-oracle instances and the application counterexample for the named capacity boundary.

```sh
python -m pytest -q tests/test_optimizer_oracle.py tests/test_optimizer_trust.py \
  tests/test_operational_inference.py
```

Begin engineering with a small role-capacity hard-budget model, exact paid-minute accounting and protected commitment inputs, then add joint station service profiles and individual schedules behind separate validation gates.
