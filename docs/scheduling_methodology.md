# Workforce scheduling and mathematical verification

## Requirements and staffing scope

A planning bucket represents one interval at one location. An ordinary staffing floor applies to a single role. Static rules supply a constant minimum, ratio rules use the ceiling of demand divided by units per worker, and threshold rules activate a minimum at the specified demand level. The basic planner uses the largest applicable floor for each role and bucket. The operational API also supports explicitly additive workload and core rules.

A fixed window specifies a minimum total of active workers drawn from its eligible roles. The compiler includes those roles across the operating grid, including roles without an ordinary rule. This allows a shift to begin before the window or end after it to satisfy a duration restriction. Every worker has exactly one role on each modeled shift. The same active worker counts toward their ordinary role floor and every simultaneous floor that accepts that role. Independent jobs requiring separate people need dedicated role requirements or explicitly additive workload rules.

## Decision variables and objective

For every allowed contiguous interval, role and location, an integer variable counts workers starting that shift. Candidate coverage stays within a continuous, same-day operating grid. Start increments apply to the start of active coverage. Shift length limits apply to the paid duration, including configured pre- and post-shift buffers. A full-period restriction admits only shifts covering that entire period. A core continuity floor counts only workers whose individual shifts cover the whole requested span.

The solver enforces role availability as a hard cap on the total workers active for that role, location and bucket. Caps can differ between buckets in the solver input. Each site and role has one wage per run. The supported planning unit is anonymous role capacity. Named employee skills, availability calendars, minimum rest, cross-location travel, weekly hours and overtime require an employee assignment model.

1. HiGHS minimizes the weighted sum of unmet ordinary, fixed-window and continuity requirements. Ordinary shortages use the configured role weight, which defaults to one. Each unmet unit of a fixed or continuity floor has weight one.
2. HiGHS constrains the penalty to the first-stage optimum and minimizes wages for the selected shifts. Both stages request a zero relative optimality gap. Decimal weights and wage rates are converted to proportional integer units for these comparisons. After the solve the engine recomputes coverage and the weighted penalty from the selected integer shifts and checks the caps and first-stage objective.

Shift cost equals workers × paid hours per worker × the applicable hourly wage. Active hours measure the coverage endpoints and paid hours include buffers. Aggregated costs use unrounded shift contributions. Currency rounding belongs at display time.

## Feasibility and units

All coverage floors in this formulation permit explicit shortages. A valid set of hard restrictions always admits an empty staffing plan. If a cap prevents full coverage, `solver_status=optimal` and `coverage_status=soft_shortage` can coexist. When duration, grid or start restrictions eliminate all candidate intervals, the solver reports `no_candidate_shifts` and computes the unmet floors against zero staffing. An invalid input or an unsuccessful solver stage produces an error. An optimal status applies to this finite set of allowed shifts and the two stated objectives.

| Result | How to read it |
| --- | --- |
| Ordinary shortage slots | Sum of positive role-specific deficits across buckets. |
| Fixed shortage slots | Sum of positive fixed-window deficits. Overlapping rows can describe the same missing person. |
| Uncovered worker-slots | Minimum additional physical heads by role that would fill all ordinary and fixed floors in each bucket, summed over locations and times. A worker missing for two intervals contributes two slots. |
| Continuity shortage | Missing workers on single shifts spanning an entire continuity requirement. This has a separate unit from a bucket shortage. |
| Weighted shortage | Objective penalty over all unmet constraints. It may count several policy violations caused by one missing worker. |

To compute physical shortage, first add the necessary missing workers for each ordinary role. Credit them toward every eligible fixed window. For residual windows, find the minimum number of additional workers by role that satisfies all residual floors simultaneously. With a shared eligible role, the largest residual floor suffices. For other overlaps, solve an integer covering problem. This count describes additional capacity needed in a bucket. Hiring or scheduling those people subject to the original caps and shift restrictions is a separate feasibility question.

For example, with no staff, ordinary floor A = 1 and shared floors AB = 2, BC = 1 and D = 1, five unit-weight obligations are unmet. Three additional workers, one each of A, B and D, satisfy all the floors. Continuity constraints are reported separately even when every individual time bucket already has enough workers.

## Independent reference calculation

The regression oracle enumerates individual binary attendance patterns for a short operating period and keeps each contiguous pattern whose paid duration, start time and continuity satisfy the fixture policy. It enumerates multisets of those workers within the supplied role availability, counts each worker directly against each requirement and compares exact rational pairs of weighted shortage and wage cost. A separate enumeration of additional role mixes verifies the physical worker-slot ledger. Comparisons accept equally good schedules and verify each selected shift, its paid and active time, its wage and the realized coverage.

The suite covers 48 fixed random seeds, the two-location and fixed-only wage counterexamples, and a named-availability boundary case. In that case two people are each available for a different half-hour. Aggregate capacity allows a one-hour shift, while individual availability leaves two half-hours uncovered under a one-hour minimum. It also tests impossible full coverage, per-bucket caps, an empty candidate set, overlapping eligible roles, paid buffers and continuity. Enumerated roles have explicit aggregate availability. The exhaustive search is restricted to small test fixtures.

```bash
python -m pytest -q tests/test_optimizer_oracle.py tests/test_optimizer_trust.py
```

## Forecast CSV entry point

Supply a CSV with `location_id`, `bucket_start` and `prediction`.

```bash
python src/plan_staffing.py \
  --forecast path/to/future_forecast.csv \
  --config configs/sample_business.json \
  --out staffing_plan_output
```

The command writes role requirements, selected shifts, ordinary and fixed coverage, a shortage ledger, a plan summary and a weekly schedule workbook.
