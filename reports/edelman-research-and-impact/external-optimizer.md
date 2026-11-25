# External optimizer benchmark

## Restricted INRC-II weekly schedules

The organizer’s public 2014 test archive supplied original minimum shift-skill requirements and nurse skill eligibility. All 30 available week files across the 5-, 12- and 21-nurse scenario families were scored. These externally authored synthetic files use generated rosters and coverage examples. No employer costs, employee availability or observed outcomes were available. Surrogate time intervals, reviewed equal per-day work limits and positive synthetic nurse-specific wages made a common, narrowly scoped comparison possible. Benchmark IDs are remapped in derived schedule receipts. The archive itself is retrieved from the organizer. The organizer lists it as publicly accessible test material and no separate redistribution license was located. [Data access and formats](https://mobiz.vives.be/inrc2/?page_id=20)

The supported subset maintains one assignment per nurse per date, original minimum staffing for every day and shift-skill pair, and matching nurse skills (H1, H2 and H4). There is one synthetic work site. The common objective is minimum modeled pay with each required staffing cell filled exactly. Because rates are positive and there are no minimum assignments or pay unrelated to coverage, departures above minimum can be removed without worsening this common objective. The adaptation excludes forbidden consecutive shift transitions (H3), all week history, across-week rules and every published soft penalty. Results apply to single weeks of the restricted problem. Official INRC-II requires solving sequential weeks and evaluating contract preferences and counters with its official simulator and validator. [Official rules, Ceschia et al., March 7, 2015](https://mobiz.vives.be/inrc2/wp-content/uploads/2014/10/INRC2.pdf) · [Frozen adaptation protocol](adaptive-protocol.md)

## Actual comparative results

| Exact method | Valid schedules | Proven optimum | No optimality proof | Median observed time |
| --- | ---: | ---: | ---: | ---: |
| Workforce AI named MILP | 30 / 30 | 30 | 0 | 41.9 ms |
| Independently written OR-Tools CP-SAT | 30 / 30 | 9 | 21 | 12.009 s |
| Independent specialized minimum-cost flow, follow-up | 30 / 30 | 30 | 0 | 0.690 ms |

The two initial formulations agreed on all nine cases where both proved the optimum. The other CP-SAT runs produced valid incumbents and exhausted the 12-second solver-phase limit. Independently checking the resulting schedules and costs showed that all 21 incumbents matched the product's objective as well, with optimality unproved by CP-SAT. The specialized follow-up used an integral flow network from a source to date-specific nurses, on to shift-skill demand nodes, and then to the sink. It independently proved all 30 common optimal costs. This architecture fits the restricted assignment problem. The original INRC-II problem breaks that decomposition by linking consecutive days and weeks. [Restricted adapter](../../examples/edelman_research_inrc2.py) · [Exact flow follow-up](../../examples/edelman_research_inrc2_flow.py) · [Follow-up protocol](inrc2-flow-followup-protocol.md)

The CP-SAT choice and default search settings affect proof time. The independent methods are comparators for these formulations and options on one Apple Silicon machine. Product measured times include adapter-specific processing inside its solver, while the specialized flow timing includes model construction. Both initial formulations use a nominal 12-second wall-time budget inside their mathematical phase. The network follow-up has no explicit solver deadline. These figures do not establish generalized solver rankings or official standings.

The package used Python 3.12.14, SciPy 1.18.1, pandas 3.1.1 and the free OR-Tools 9.14.6206 wheel. Keep the optional comparator dependency outside the production installation. Source archive SHA-256 is `8be422f6612fa20b894ca43ee1fcb1a7f3f4f911b17eaa9d27145a200ea38b70`. Local receipts include `inrc2-cases.jsonl`, `inrc2-summary.json`, `inrc2-flow-summary.json`, run logs and frozen hashes. [Original test JSON archive](https://mobiz.vives.be/inrc2/wp-content/uploads/2014/08/testdatasets_json.zip)

```sh
python -m pip install 'ortools==9.14.6206'
curl -fL 'https://mobiz.vives.be/inrc2/wp-content/uploads/2014/08/testdatasets_json.zip' -o /tmp/inrc2-test.zip
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python -m examples.edelman_research_inrc2 --archive /tmp/inrc2-test.zip --out /tmp/edelman-adaptive
python -m examples.edelman_research_inrc2_flow --archive /tmp/inrc2-test.zip --out /tmp/edelman-adaptive
```
