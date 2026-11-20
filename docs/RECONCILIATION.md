# Pre-refactor reconciliation

Baseline: GitHub `main` commit `67c85bd05d59215d72b714a6958d33319d69ccea`; authoritative application: the audited local `workforce-planning-analytics-main` snapshot. The feature branch retains GitHub history and overlays that snapshot. GitHub-only CI, Streamlit configuration, figure generator and figures remain present.

Substantive differences (excluding line-ending-only changes): `app.py`, `README.md`, `configs/sample_business.json`, `data/README.md`, six sample CSVs, `docs/forecasting_evaluation.md`, `docs/methodology.md`, `docs/readme_storyboard.md`, `src/baseline_pipeline.py`, `src/demand_builder.py`, `src/forecast_candidates.py`, `src/forecast_confidence.py`, and tests for demand, candidates, confidence and standardized preparation. Local-only additions include `planning_engine`, `planning_scenarios.py`, the coffee-shop demo configuration/workbook, three test modules, and all eleven audit documents. Other tracked Python modules, dependencies and documents differ only in line endings. Compare using `git diff --ignore-space-at-eol 67c85bd` and `git status` for complete file-level evidence.

Material behavior conflicts: main's Conservative level is P95 and uses residual calibration; audited behavior is P90 and supports direct q50/q80/q90. Main's legacy baseline pipeline expects anonymized snake-case fields; the audited pipeline expects original source-style column names. Main's sample business hours and fixture contents also differ. The audited versions are retained as explicitly directed; GitHub's versions remain recoverable from `67c85bd`. These are real compatibility differences and require review before considering both paths interchangeable. The alternate Holt-Winters frequency handling also differs; no merge of computational behavior was attempted.

Baseline test: `python -m unittest discover -s tests -v`, Python 3.14, normal Windows temporary-directory access: 36 passed, 0 failed, 0 skipped, 10.090 seconds. The earlier sandboxed run produced five `PermissionError` exceptions accessing its temporary directories; those five tests pass with normal OS access. This indicates the sandbox/temp access was the observed cause; it does not establish application behavior in every environment.

The original local snapshot remains unchanged. The audited Coffee Shop workbook is an untracked local input; verify redistribution rights before adding it to a shared repository. Do not publish client-derived material.

## Decision log

- Preserve audited forecast quantiles, audited input column conventions, business hours and fixtures. Main's P95 and snake-case legacy path are deferred alternatives, available in the parent commit.
- Retain main-only CI, Streamlit settings, figures and figure generator. No behavioral main-only change was merged into the engine.
- The local coffee-shop workbook is excluded by `*.xlsx`; `test_coffee_demo_config.py` checks its presence, so a fresh checkout without that file cannot pass that test or run the bundled demo. No synthetic replacement is claimed to be parity with it.
- Main's anonymized sample headers and audited legacy headers differ, and the audited data README still describes main's names. This documentation mismatch requires correction, without changing either computational interpretation.
