# Named roster admission and bounded repair

The current competition application supports **up to 80 named employees per imported roster**. This is a two-layer validated product boundary. The roster import limits CSV/XLSX rows to 80, and the typed `NamedRoster` worker tuple independently limits the same count. The typed minimum-rest evidence map also has 80 slots. The capacity diagnostic assumes at most 80 expanded assignment slots after checking the easy simultaneous staffing bound. Fresh probes admitted 79 and 80 employees through both the importer and typed roster, and rejected 81 through both before candidate generation. The limit was present at the introduction of named rostering. The source and execution do not identify a measured failure at worker 81 or a solver memory ceiling of 80. [Import validation](../../backend/workforce_inputs.py) · [Named model](../../src/planning_engine/named.py) · [Capacity evidence](../../src/planning_engine/feasibility.py)

The MILP has separate production safeguards, including 5,000 requirement rows, 12,000 candidate placements, 500,000 matrix entries, a 31-calendar-date scope and a 12-second internal solve limit. The importer also governs file bytes and availability rows. Increasing only the roster count can still encounter any of these. No product validation limit changed.

## Matched stress and integrity checks

The new synthetic fixture uses a 14-day grid with four sites, two simultaneous roles per site and two daily periods. There are 224 exact one-hour assignments, eight protected original assignments and eight removed source availability windows following a known disruption. Both approaches aim for full coverage, minimize additions and removals, then minimize wages under the same exact $3,818.58 cap, including $8.50 confirmed cancellation pay. Half-open windows prevent overlaps. Staff can qualify for multiple roles and can work at one local site per time window. The 20/60/80 runs use the production roster. Research runs above 80 inherit the production model with only the worker tuple maximum raised. All candidate, matrix, duration, locked wage, overlap, and solve safeguards remain active. No endpoint or product validation path accepts the research schema.

Full repair allows the entire assignment domain to move except the original protected assignments. Bounded repair locks all 216 surviving assignments and keeps substitute candidate windows only at the affected sites and periods. This restriction is **provably lossless for the edit-first objective on this fixture**. Exactly eight unavailable assignments must be removed and exactly eight must be added to replace them, so 16 edits is a global lower bound. A separately coded minimum-cost matching for the replacement workers yields a feasible complete schedule at that bound, with the cheapest wages among all 16-edit solutions. The fixture's weekly limit of 14 one-hour shifts cannot couple two different start times, because each week contains exactly 14 periods and a worker may take at most one shift per period. The checker also independently verifies selected hour, site, role, availability, weekly total, no overlap, all applicable locks, exact wage/cancellation totals and full coverage. A more general absence, budget cut or chained eligibility repair might require touching otherwise unaffected assignments and could make this neighborhood infeasible.

| Workers | Full candidates | Full elapsed / peak RSS | Bounded candidates | Bounded elapsed / peak RSS | Optimum wages at 16 edits |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 20 | 804 | 121 ms / 151 MiB | 246 | 84 ms / 150 MiB | $3,681.89 |
| 60 | 2,820 | 211 ms / 158 MiB | 359 | 95 ms / 150 MiB | $3,663.78 |
| 80 | 3,828 | 275 ms / 160 MiB | 412 | 104 ms / 150 MiB | $3,657.19 |
| 100 research | 4,836 | 327 ms / 164 MiB | 462 | 90 ms / 151 MiB | $3,657.19 |
| 160 research | 7,860 | 523 ms / 171 MiB | 626 | 107 ms / 153 MiB | $3,654.37 |
| 240 research | 11,892 | 807 ms / 185 MiB | 843 | 130 ms / 153 MiB | $3,653.28 |
| 320 research | Refused at 12,000-candidate guard | 330 ms / 156 MiB until rejection | 1,060 | 156 ms / 154 MiB | $3,652.26 |

All 13 admitted solver runs returned optimal and reconciled with the exact analytical edit and wage targets, with zero uncovered slots. The full 320-worker run was refused during candidate generation. Its refusal establishes neither mathematical infeasibility nor a timed-out solve. The independent bound and matching result prove the bounded 320-worker outcome in the original, unrestricted mathematical fixture. The reported times cover the solver call and result check; process peak RSS includes the interpreter and libraries. Each row was a single fresh child process on the same arm64 Mac, Python 3.12.14 and SciPy 1.18.1, with BLAS threading limited to one. Times are engineering measurements on one fixed grid and scenario family, without cloud, hosted CI, concurrency load, upload/browser time, or field records. [Research runner](../../examples/edelman_validation_scale.py)

The evidence supports preserving the 80-worker release limit. For larger pilot candidates, investigate a bounded repair path on authorized rosters with binding rest, weekly hours, cross-location coverage and multiple simultaneous changes. Expand the neighborhood when no feasible repair exists or when an independently established minimum budget cannot be met. Confirm performance and the mathematical status on the intended workload before changing either import or engine validation.

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m examples.edelman_validation_scale \
  --out outputs/local-evidence/edelman-competition-validation/scale/held.json
```
