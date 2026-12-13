# Reproduce the synthetic demonstration

This procedure uses the generic repository demonstration and included synthetic data. The completed registration-only research uses a separate input contract, a four-week horizon and different staffing rules. [Demo data contract](demo/data_contract.md) · [Client application contract](client_data_contract.md)

## Set up

Use Python **3.12**. The checked environment is listed in the closeout verification evidence. The commands below use a POSIX shell. On Windows, activate with `.venv\Scripts\Activate.ps1`; Windows execution has not been verified for this candidate.

```bash
git clone https://github.com/aadimandal/workforce-planning-analytics.git
cd workforce-planning-analytics
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
```

GitHub access is required. Until the candidate is approved and integrated, perform the same setup in the delivered local candidate checkout. Keep the sample configuration and data together.

## Run the pipeline

Run from the repository root. The small joined fixture exercises data preparation. The separate generated 16-week history supplies enough observations for chronological model comparison. Use a fresh output directory if you want to retain previous runs.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

python src/prepare_standardized_demand.py \
  --input data/sample/session_detail_source.csv \
  --config configs/sample_business.json --out prep_output

python src/forecast_candidates.py \
  --input data/sample/synthetic_demand_16_weeks.csv \
  --config configs/sample_business.json --out forecast_output \
  --mode score --select-best --selection-metric wape --days 7

python src/plan_staffing.py --forecast forecast_output/forecast.csv \
  --config configs/sample_business.json --out staffing_plan_output

python src/baseline_pipeline.py --data-dir data/sample --location-name "Site A" \
  --window-start 2026-08-03 --window-end 2026-08-16 --out baseline_outputs

python src/generate_synthetic_demand.py --out forecast_output/regenerated_demand.csv
python -m pytest -q
```

| Stage | Outputs to check |
| --- | --- |
| Prepare | `prep_output/demand.csv`, `operating_calendar.csv` and the run manifest |
| Evaluate and score | Candidate metrics, `model_selection.json` and `forecast.csv` |
| Plan | `staffing_plan_output/staffing_schedule.xlsx`, coverage, shifts and the plan summary |
| Review baseline | Synthetic shifts, payroll and revenue diagnostics in `baseline_outputs/` |
| Regenerate | `forecast_output/regenerated_demand.csv` can be compared with the committed 16-week fixture |

On the verified synthetic run, seasonal EWMA was selected with WAPE **11.20%**. The role-level optimizer reported **zero weighted shortage** on the seven-day synthetic forecast. These numbers are reproducibility checks on this fixture.

Pandas may emit deprecation warnings for date-accessor aliases. Reproduction uses the tested version specified in the dependency file.

## Open the local demonstration and website

```bash
python -m streamlit run app.py --server.address 127.0.0.1
```

On **Home**, use the ready demand CSV option and enable **Use the included synthetic sample**. Select **Evaluate and select model**, then **Create forecast and staffing plan**. On **Staffing plan**, select **Download the Excel staffing schedule**. See the [application workflow](app_usage.md).

```bash
python -m pip install -r requirements-docs.txt
python -m mkdocs build --strict
python -m mkdocs serve
```

The site is served locally at `http://127.0.0.1:8000/`. The build uses the Markdown and assets committed under `docs/`.
