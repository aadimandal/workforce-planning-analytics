# Workforce scheduling with mixed-integer optimization

The completed client planner converts a workload estimate into an active trainer requirement, selects a feasible set of same-day shifts, then assigns those shifts to anonymous worker positions and totals modeled paid time. It runs the shift selection by week for each forecasting and scheduling option.

## Convert workload to trainer requirements

Let `qₜ` denote the selected forecast in operating half-hour `t`. Let `m` be the minimum number of trainers, `k` the workload units per trainer, and `C` the facility capacity.

```text
rₜ = max(m, ceil(qₜ / k))      uncapped required trainers
Rₜ = min(C, rₜ)               requirement passed to the shift solver
```

The documented pilot model uses `m = 2`, `k = 4`, `C = 8` and a minimum active shift of two hours. These are planning assumptions. The model records the original uncapped requirement so demand above capacity stays visible. For historical scoring, apply the same uncapped conversion to recorded workload.

## Enumerate candidate shifts and solve each week

A candidate `s` covers a contiguous sequence of open half-hours within one day and meets the minimum active duration. Let `hₛ` be its active duration in hours, `aₜₛ` equal one when it covers interval `t` and zero otherwise, and `xₛ` be the number of copies selected.

```text
minimize   Σₛ (hₛ + 0.5 + 10⁻⁵) xₛ

subject to Rₜ ≤ Σₛ aₜₛ xₛ ≤ C   for every open half-hour t
           xₛ ∈ {0, …, C}        for every candidate shift s
```

The objective measures active hours plus a half-hour surrogate for paid buffers and a small additional term per copy. A fixed wage multiplier would preserve ordering for this surrogate. The implemented objective operates in hours. The final modeled wages are calculated after worker assignment.

The application uses `scipy.optimize.milp` with HiGHS. Interval coverage is supplied as a sparse constraint matrix, with a 90-second solve limit and a 1% relative mixed-integer gap setting. The planner checks the solver's success status, converts the returned integer quantities, and independently verifies that scheduled coverage satisfies the lower and upper bounds. An unsuccessful solve does not yield a staffing recommendation.

## Scheduling choices

| Policy | Eligible shift starts |
| --- | --- |
| Cost-efficient | All enumerated starts fitting the operating grid and minimum duration. |
| Peak-ready | Weekday starts strictly later than 4 PM and strictly earlier than 7 PM are removed. On the half-hour grid this removes 4:30 through 6:30 PM inclusive. Weekends keep the unrestricted eligibility rule. |

Both policies use the same objective and coverage constraints. The start-time restriction uses local clock time. Pairing the two policies with Lean Q80, Balanced Q90 and Safety-first Q95 produces six alternatives. See the [forecasting methodology](methodology.md) for the quantile definitions.

## Assign anonymous workers and compute pay

After the integer solve, the default registration-only planner greedily assigns the chosen copies to anonymous workers without overlapping active intervals. It prefers assignments with smaller increases in paid gap and buffer time, then favors continuity and previously allocated workers. Every assignment must stay within 40 modeled paid hours per worker each week.

A same-day gap strictly shorter than one hour joins the adjacent active intervals into a paid block and is paid. A gap of one hour or longer starts a new paid block. Each block includes 15 minutes of preparation and 15 minutes of cleanup. The system totals active coverage, gap time and buffers from the final assignment, then multiplies paid hours by the assumed hourly wage to estimate wage expense. Anonymous positions require a manager to check real staff availability and make assignments.

The solver's gap and objective describe candidate-shift selection. Actual payroll depends on worker assignment, the applicable pay rules, and realized staffing. An optimization result for shift selection alone provides no global payroll guarantee.

Historical labor expenses, schedule rows, and outcome figures are withheld pending disclosure approval.
