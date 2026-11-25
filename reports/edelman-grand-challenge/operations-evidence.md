# Optimization, forecast and product evidence

## Product and mathematical boundaries

The production app keeps a React/TypeScript workspace over FastAPI, immutable SQLite planning inputs/runs, Python forecast candidates, SciPy/HiGHS MILP and spreadsheet exports. The optional local Ollama router can propose approved operations. The typed payroll lane compiles scope, a ceiling and a coverage choice directly. A propose action does not dispatch the MILP. The active ledger reference, planning input and inherited scope are checked again when the solver result is published. No learned architecture evaluated in the research tournament is on that path.

For anonymous planning, integer counts over site/role/time shift candidates cover a dated forecast-to-headcount grid subject to explicitly configured paid lengths, fixed minima and coverage. Strict coverage is a bound. If shortages are explicitly permitted, weighted shortage is minimized before modeled wages. Named planning chooses employee/shift binaries with dated availability, role eligibility, overlap, paid-hour bounds and applicable locks. Some site limits, worker rest, premiums and breaks have structured support with specified conditions. Review [named solver inputs](../../src/planning_engine/named.py) and [exact cases](../../tests/test_named_schedule_repair.py) for coverage before claiming any wage or employee policy is supported. Employment-law interpretations, preference fairness and generalized labor policy are outside the validated use case.

A wage ceiling uses integer cents, with backend accounting in wage-cent-minutes. A strict feasible minimum can explain a hard wage-cap failure only after predicting the same date/site scope and independently establishing full coverage without the cap. When mandatory employee, role or commitment conditions prevent full coverage, a higher budget can leave the problem infeasible. The bounded system reports protected-commitment conflicts, an exact wage floor when proven, and allowed comparison points. A general minimal conflict certificate covering arbitrary interacting business constraints remains open. [Prior proof and diagnosis methodology](../edelman-research-and-impact/formulation-and-infeasibility.md)

Minimum disruption measures additions and removals of exact assignments. Replacing a person on one interval typically counts as two edits. Released shifts contribute separately authorized money-only obligations. When parent contracts preserve the original rate, do not reprice that obligation at a new roster rate. Availability approval alone retains all protected assignments and the original plan. The repair solver cannot proceed around a protected-commitment conflict until the user confirms the exact release. The reviewed operation changes one availability version and publication uses current parent and availability checks. The UI names each worker, shows both availability windows and leaves all release boxes unselected.

## Reproducible product story

Run `python -m examples.edelman_grand_workflow --out /tmp/edelman-flagship.json`. The script creates a fresh local database and imports 35 days of fictional site demand and a separate three-person roster. Forecasts use a walk-forward seasonal median candidate and a confirmed bookings-to-coach coverage ratio. In the first role-level plan, a dated chat request selects the studio and strict coverage under $314.99. Structured entry into the same solver establishes the same $315 minimum. The follow-up raising the ceiling by one cent retains site, dates and coverage. Both funded paths produce identical forecast and shift fingerprints, no uncovered intervals and exactly $315.00 of wages.

The named parent costs $320.00 and has three protected shifts. The conversation submits two precisely dated absences together, creating one read-only review. Confirming publishes one availability version for both employees. A repair remains blocked until two exact commitments are released with $11.25 and $8.75 separately authorized. The unrelated commitment remains intact. A $354.99 wage cap fails; $355.00 funds both wage-first and edit-first repairs with full coverage and four edits. On this fixture the two objectives tie. The approved workbook reconciles wages, both release amounts, the retained commitment and each worker's source clause and confirmed availability version. Approval is a plan record within the workspace. The replay does not send a schedule or payroll record.

The companion browser tests exercise real review, prior approved roster handling, exact paid release and downloadable repair, plus the combined two-employee review. The complete evidence path is an ASGI engineering replay on synthetic data.

## Exact verification and external solver check

A fresh replay matched **119** oracle points across **24** bounded cases, with 19 feasible and five infeasible instances. Four comparisons at edit limits were infeasible. Within the feasible cases, giving a 2% allowance over the unconstrained wage floor avoided edits on 13/19, with a median of two fewer and a $0.10 wage increase. At 5%, 16/19 avoided edits, with medians of four fewer and about $0.41 more. These are small fixture results with full modeled coverage. Objectives, coverage and obligations are checked by the independent enumerator. [Oracle](../../examples/edelman_local_frontier.py)

A separate replay using the organizer's original hash-matched JSON archive produced **30/30** optimal-cost matches between the named production MILP and the independent integer min-cost-flow network. The restricted one-week mapping retains H1/H2/H4, uses artificial shift times and a synthetic wage objective, and omits the rest of the original benchmark constraints and competition scoring. See the [exact network reproduction](../edelman-research-and-impact/inrc2-flow-followup-protocol.md) and [original INRC-II organizer](https://mobiz.vives.be/inrc2/). Broad benchmark compatibility remains open.

The separate [two-stage experiment](robust-results.md) holds realized-scenario wage caps, mandatory floor, protected shifts and recourse timing constant. Robust policies are evaluated in the research script. The production repair engine replays individual recourse problems. The application does not expose two-stage reserve selection. No bulk leave model, missing coverage rule, or generalized break/premium claim follows from these bounded checks.

## Demand and service

We reran the fixed external rolling-origin experiment on 1,344 held-out hours per source. Each origin uses past observations, fixed preprocessing and registered candidates. UCI Seoul bike rentals and UK Online Retail invoice counts are demand proxies. Data carry no applicable rosters, wage or service records. [Forecast design and source hashes](../edelman-research-and-impact/external-forecast-protocol.md) · [Source report](../edelman-research-and-impact/external-forecast-results.md)

| Source | Seasonal naive WAPE | Production selection WAPE | Peak hours covered by the respective point forecasts |
| --- | ---: | ---: | --- |
| Seoul | 46.59% | 36.34% | 43.80% versus 14.05% |
| UK retail | 37.96% | 32.21% | 33.52% versus 17.88% |

The frozen validation-only selector did worse on retail (47.17%). Empirical peak coverage of the production prediction plus its nominal 90% upward adjustment reached 62.81% and 46.93% on Seoul and UK retail. Aggregate accuracy, calibration and availability of sufficient capacity for peaks are distinct outcomes. A more selective response to isolated peaks needs a new preregistered evaluation. Holt–Winters emitted convergence and frequency warnings on some folds.

The fresh synthetic queue replay held six arrivals and 120-second services fixed. One restaurant cashier at $165 modeled wages averaged 300 seconds conditional on service start. Three at $255 modeled wages averaged 60 seconds and met the tested exceedance target. With zero cashiers, all six remained unfinished at close, so a mean wait among starters is undefined and exceedance is bounded from 0 to 100%. The coffee scenario moved from $261 with two baristas and roughly 46.9–52.1% modeled wait exceedance to $342 with three and roughly 1.0–1.7%. These are timing simulations and conditional prices. No local business arrival, wait, abandonment or service records contributed. The [prior external queue study](../edelman-research-and-impact/external-queue-results.md) remains separate and also relies on assumptions bridging demand to service.

## Scalability

The inherited 60-worker, three-site, 28-day scenario exposes a conditional cost–stability curve. Under an identical $4,897.84 ceiling and complete coverage, wage-first cost $2,832.04 for 330 edits and edit-first $4,868.92 for two edits. The $2,036.88 difference measures the price of stability on that exact fixture. The separately frozen [108-shock multiday study](disruption-results.md) found a median 14 fewer edits for $11.20 more at a 2% wage allowance on 91 feasible comparisons with identical modeled shortages. Its CP-SAT comparator verified 91 wage and 107 disruption conclusions, including each of 17 infeasibilities. Eighteen independent objective checks reached their proof limit.

The fresh one-role scale replay obtained both production solver optima at 20 workers (139 candidates, 22 ms for either policy), 60 (2,015 candidates, 154/189 ms) and 80 (2,687 candidates, 207/248 ms), with full coverage. The three admitted sizes differ in sites and horizon. Peak process RSS across them was approximately 168 MiB. The 100-worker configuration was rejected by the 80-worker roster admission limit before solving. These measurements cover a narrowly constructed grid and one known unavailable shift, with one sample per size and no browser server in the measured process. Workloads with broader skill eligibility, multiple simultaneous roles, timeouts, tail-latency budgets and multi-tenant requests require separate tests. Fresh queue-only timing grew from about 0.02 to 0.19 seconds between eight and 80 intervals at 24 replications. [Scale runner](../../examples/edelman_grand_scale.py) · [Historical larger MILP case](../edelman-research-and-impact/adaptive-scheduling.md)

## Decision and trust boundaries

```mermaid
flowchart LR
  Upload["Demand, roster and availability uploads"] --> Input["Review approved data and configuration"]
  Manager["Manager request and corrections"] --> Draft["Typed requirement draft with source spans"]
  Router["Optional local routing"] --> Draft
  Input --> Review["Review current specification"]
  Draft --> Review
  Review --> Solver["Forecast and constrained optimization"]
  Solver --> Outcome["Infeasibility evidence or verified proposal"]
  Outcome --> Decision["Authorize named schedule or exact commitment release"]
  Decision --> Repair["Repair against new version and retained locks"]
  Repair --> Record["Reconciled workbook and durable audit trail"]
```

The experimental classifiers and two-stage reserve model publish local research receipts. They have no application dispatch path.
