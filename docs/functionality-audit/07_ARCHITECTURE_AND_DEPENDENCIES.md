# Architecture and dependencies

```mermaid
flowchart LR
  UI[app.py Streamlit] --> TAB[tabular_input]
  UI --> DB[demand_builder]
  TAB --> CAN[Canonical demand]
  DB --> CAN
  CAN --> FC[forecast_candidates / forecast_baseline]
  FC --> CF[forecast_confidence]
  CF --> CR[coverage_rules]
  CR --> OPT[staffing_optimizer]
  OPT --> WB[schedule_workbook]
  UI --> WF[planning_engine.workflow]
  WF --> FC
  WF --> CF
  WF --> CR
  WF --> OPT
  WF --> WB
  CLI[prepare_standardized_demand / plan_staffing] --> CAN
  LEG[baseline_pipeline] -. separate legacy path .-> LEGOUT[legacy outputs]
```

```mermaid
sequenceDiagram
  participant U as Manager
  participant UI as Streamlit
  participant W as workflow
  participant F as Forecast modules
  participant C as Coverage rules
  participant O as MILP optimizer
  participant X as Workbook
  U->>UI: upload/map demand and configure plan
  UI->>UI: validate/build canonical demand
  UI->>W: run_planning_workflow
  W->>F: rolling candidate backtest and select best
  W->>F: future forecast and confidence adjustment
  W->>C: compile role/fixed requirements
  W->>O: solve shortage, then cost
  W->>X: write schedule workbook
  X-->>UI: XLSX bytes
  UI-->>U: summaries, grids, download
```

Runtime dependencies: pandas, numpy, scipy MILP/sparse support, openpyxl, Streamlit, and optional statsmodels/scikit-learn model dependencies. There is no web-service boundary today; FastAPI must wrap module functions rather than import `app.py`.
