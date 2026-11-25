# Experimental named scheduling

Named roster previews assign pseudonymous workers to actual role and location shifts on the approved forecast grid. The route uses an immutable basic run and rechecks its current approved planning input before and after the solve. A preview can show a proved infeasibility or an exact supported assignment. Preview results are experimental and remain separate from anonymous runs, operational approval, chat and schedule export.

## Manager-supplied inputs

| Input | Meaning |
| --- | --- |
| Worker ID | Opaque label, unique within the roster. Use pseudonymous identifiers for local experiments. |
| Eligibility | Approved location-role pairs. Each assignment must use one listed pair and include every requested skill for the role. |
| Availability | Local half-open paid-time windows by site, net of external commitments. Adjacent windows at the same site combine. An empty list means unavailable. |
| Wage | Whole USD cents per regular hour. Protected shifts explicitly preserve their original rate. |
| Shift duration | Explicit employee paid-minute minimum and maximum. The approved basic policy supplies bucket grid, eligible start increments, and paid preparation and cleanup. |
| Weekly limits | Maximum employee paid minutes and explicit outside-plan paid minutes, including zero, for every affected week. A declared workweek start weekday defines midnight-to-midnight local accounting periods. Outside-plan minutes include paid obligations outside this preview. |
| Protected shifts | Worker, site, role, active and paid endpoints, and original regular wage. The exact assignment and rate are required. A conflict or duration mismatch is infeasible. |
| Coverage policy | `required` for hard ordinary and fixed-window minima, or `minimize_shortages` for authorized soft gaps minimized before wages. Both enforce role caps, paid-time conflicts and workforce rules. |

The planner resolves one IANA timezone from the approved input. Timestamp inputs are unzoned local ISO clock times on whole minutes. Ambiguous or skipped grid intervals are rejected. Candidate paid spans must have a consistent timezone offset, and paid padding may cross midnight. Each paid minute is charged to the week where it occurs, including the preceding week when applicable.

## Mathematical formulation

Shared anonymous shift geometry enumerates contiguous active periods contained in one local operating day. For each geometry \(j\) and eligible worker \(e\), binary variable \(x_{ej}\) chooses one assignment. A candidate exists when its entire paid interval is within the declared site availability, its role skills match and both shift-duration limits hold. The model enforces:

- A paid-start clique inequality \(\sum_{(e,j)\in C} x_{ej}\le 1\) for every worker and every overlapping group of half-open paid spans, across roles and sites.
- Weekly accounting \(L_{ew}+\sum_j m_{ejw}x_{ej}\le H_{ew}\), with declared outside-plan minutes \(L\), candidate paid minutes \(m\) and employee cap \(H\).
- Ordinary active-coverage and fixed-window floors, plus hard concurrent role caps. A fixed-window contribution requires the same eligible shift to span that floor's entire interval. A worker can hold only one active assignment at once. Compatible fixed floors retain the existing reusable headcount semantics.
- Binary lower bound one for each protected assignment. Its paid endpoints and original rate enter the exact cost.

For required coverage, the objective is the exact minimum modeled wages. For explicitly authorized shortage, integer slacks measure uncovered minima. The first solve minimizes weighted shortage, and the second fixes that optimum while minimizing wages. An assignment with \(p\) paid minutes and regular rate \(r\) cents per hour costs \(pr\) sixtieths of a cent, reconciled before division by 6,000 for USD. Paid padding is part of wages and conflict accounting but does not provide active coverage.

The implementation verifies the chosen integer assignments, paid conflicts, weekly cap, protected assignments, role caps, shortage objective and exact modeled wages before returning them. A solver limit or failure remains distinct from proved infeasibility. The scope has a 31-date horizon limit, 80-worker input limit, search size limits and a shared 12-second HiGHS solve limit. Current work tests a bounded experiment. Tied exact optima may select different workers across platforms.

## Actual local validation

The fresh focused run on macOS arm64, Python 3.12.14 and SciPy 1.18.1 passed **55 tests**. The independent oracle enumerates each worker's binary attendance strings and then subsets of eligible patterns. It checks paid-minute overlap and weekly use directly, using exact rational shortage and integer wage accounting. All **48 seeded cases** agreed, including 23 optimal and 25 infeasible results. The diagnostic replay measured about 9.8 ms median and 28.1 ms maximum per tiny solver instance, including DataFrame model assembly. These timings do not estimate larger applications.

| Synthetic case | Verified observation |
| --- | --- |
| Two people each available for only one half of a minimum one-hour shift | Hard coverage is infeasible. A separate soft preview returns two uncovered worker-intervals and zero paid hours. |
| Adjacent assignments at different sites with 15 minutes of prep and cleanup | The shared worker cannot take both paid spans. An eligible second worker allows two paid hours at $40.25. |
| Protected 45-minute shift with 15 prep minutes in the prior week | Weekly use reaches 60 minutes including 45 outside-plan minutes. Original $19.25/h is preserved, so the protected shift costs exactly $14.4375. A limit of 59 minutes makes the fixed assignment infeasible. |
| One trained worker at each of two sites and one cheaper unqualified worker | The plan selects only the two site-eligible, qualified workers. Exact modeled wages are $21.50 for the two half-hour assignments. |
| Real application preview against the synthetic approved North/South forecast | An explicit protected two-hour assignment retains $19.50/h and costs $39. The preview reports shortages under the soft policy and infeasibility under hard coverage. Cross-workspace and stale input checks reject the request. The original immutable result and run list contain no roster fields or worker IDs. |

Reproduce the checks with the normal project dependencies.

```sh
python -m pytest -q tests/test_named_scheduling.py tests/test_named_scheduling_api.py
```

## Local API and limits

Send `POST /api/workspaces/{workspace_id}/named-schedules/preview` with the current workspace grant, `experimental: true`, an eligible `run_id`, and the `roster` object. Use the schemas in the local FastAPI docs or the synthetic request in the integration test. The response includes the source run and approved input references, fingerprints of the used forecast and submitted roster, choice count, solver provenance, exact wage totals, and the weekly and assignment ledgers for a proved optimum. The server can perform one named solve at a time. Roster data remains in the ephemeral response, which uses the application's `Cache-Control: no-store` session boundary. [API test and request example](../../tests/test_named_scheduling_api.py)

Hard rest periods, overtime, breaks, travel time, preferences and fairness remain outside the experimental model. Additional approved employee policies, account-level privacy and a separate approval ledger are prerequisites for publishing individual rosters. The current preview supports basic approved forecasts compiled for all scoped roles. A rolling result with anonymous commitments or a budget constraint requires an explicit future integration before it can support named assignment. Windows and Linux execution remain unverified for this slice.
