# User workflow mapping

| User | Current workflow | Features | Friction / migration need |
|---|---|---|---|
| Operations manager | upload demand, configure hours/rules, select confidence, create plan, inspect/download workbook | DATA-01..06, CAL-01..03, COV-01..05, OPT-01..06, UI-01..03, OUT-01 | Config-heavy single page; no saved run history or named staff roster |
| Manager, advanced | compare Typical/Cautious/Conservative plan trade-offs | FCST-06..08, WF-02 | Must first run backtest and understand forecast terminology |
| Analyst/admin | map raw export, diagnose parsing/calendar issues, save/share config, inspect scorecards | DATA-03..07, CFG-01..02, FCST-01..07, UI-01/02 | Mapping cannot perform source-table joins; no structured QA report UI |
| Analyst/developer | execute CLIs and inspect intermediate CSV/JSON | DATA-07/08, OUT-02, LEG-01 | CLI contract and legacy path are not manager-facing |
| Internal system | candidate generation, optimization, workbook construction | OPT-01..05, WF-01 | Future API needs typed serialization and job isolation |

Primary-manager UI should keep current defaults and plain-language explanations but move advanced model/candidate controls behind an advanced workflow. Do not hide analyst functions merely because they are not high-frequency.
