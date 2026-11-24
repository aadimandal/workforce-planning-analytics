# Reproducing the V1 checks

The baseline is commit `9ed90bc9747f633192ab58defa373fc7680243af`. The local verification host ran macOS on Apple Silicon with Python 3.12.14, Node 24.11.1 and Chromium Headless Shell 159.0.8154.6. The project README includes the clean-environment installation commands. The workflow in `.github/workflows/tests.yml` runs the equivalent checks on Linux when a pull request or qualifying push triggers GitHub Actions.

| Check | Baseline reproduction | V1 check |
| --- | --- | --- |
| Python collection | Installing only the root requirements and pytest left FastAPI and Pydantic unavailable. Collection stopped with eight module errors. | Install both Python requirements files and pytest in a new environment. Run `python -m pip check`, then `python -m pytest -q`. |
| Coffee file | The preset and Streamlit requested `data/sample/coffee_shop_sales.xlsx`. Git ignored every XLSX file, including this path. The original fixture test failed immediately. | The synthetic XLSX is included, with a Git exception limited to that file. `python src/generate_coffee_demo.py` regenerates its rows. `python -m pytest -q tests/test_coffee_demo_config.py` checks all worksheet cells against the generator, maps both stores and reconciles quantities. XLSX container timestamps may differ across generations. |
| Keyboard selection | In Chromium on macOS, focusing Demand risk and pressing End left the selected value on Typical. A bare HTML select with the same options produced the same result. | The browser test uses Shift+Tab to reach the native select, types `con`, confirms Conservative, tabs onward, and checks the protection level on the Generate plan screen. |

## Coffee Shop demonstration

The 4,518 invented transactions cover Monday, January 5 through Sunday, May 10, 2026. The saved configuration uses 112 days for training and seven for evaluation, compares five approved methods, and forecasts May 11–13. The Streamlit **Run Coffee Shop demo** action imported 7,560 open half-hours across North and South and reconciled to 13,556 historical units. It selected the seasonal median.

| Three-day plan | Result |
| --- | ---: |
| Forecast demand | 297 units |
| Paid time | 165 worker-hours |
| Direct wages, recomputed from selected headcounts, shift durations and role rates | $3,354 |
| Uncovered worker-intervals | 0 |

On this fixture the three protection levels produced the same totals. The Streamlit AppTest exercised the actual demo button, comparison and Staffing plan download. Playwright imported the same workbook through React, matched the dashboard run and workbook to the chat answer, and reconciled the North-only follow-up to that store’s forecast and shifts. Reducing the North shift-lead cap to zero left exactly 90 uncovered half-hour worker-intervals. The subsequent missing-workers question retained the same constrained run. Reopening the earlier North answer restored the original North wages, shift table and workbook. From `frontend`, use `npm run test:e2e -- coffee.spec.ts` for this workflow or `npm run test:e2e` for the complete browser suite.

The separate production smoke test opened the built React app at the FastAPI origin, asked a three-day question against the included gym sample, retrieved its immutable run and downloaded its Excel file. The browser reported zero uncaught page errors. The four CI sample-data CLI commands also completed, including 224 forecast records and a $9,350 seven-day plan with zero uncovered worker-intervals.

The Python requirements use version ranges. The evidence includes the complete resolved Python environment for this run. JavaScript installs use `frontend/package-lock.json`. Hosted GitHub Actions, a clean Windows installation and other browser engines require separate platform validation.

## Restaurant demonstrations

With the backend running, execute `python examples/preview_restaurant.py --workbook restaurant.xlsx` to generate the hypothetical lunch-driven prep example. The script retains its workspace session and writes the authenticated workbook to the selected path. Execute `python examples/inference_workflows.py --api http://127.0.0.1:8000 --explorer` to open the richer transaction example in React. The printed link grants one browser session access to that synthetic workspace. After the first visit, the browser can reopen the run using its ordinary workspace and preview URL.
