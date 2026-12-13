# Data-Preparation Workflow

1. Inventory the source exports and identify the table containing session/transaction timing, demand records, location, and status.
2. Complete a business configuration: bucket size, operating hours, included statuses, excluded event types, and source-column mapping. Ensure source timestamps are already in the business's local time.
3. Run `src/prepare_standardized_demand.py` against a single, already-joined session/registration detail CSV.
4. Review `data_quality_report.csv`. Resolve failures before forecasting; document accepted warnings.
5. Use the generated `demand.csv` and `operating_calendar.csv` as the only inputs to forecasting.

The first adapter intentionally accepts a joined detail extract rather than attempting to infer joins across arbitrary vendor exports. Vendor-specific joins belong in a separate adapter and must be reviewed before the generic workflow is used.

Example:

```bash
python src/prepare_standardized_demand.py \
  --input data/sample/session_detail_source.csv \
  --config configs/sample_business.json \
  --out prep_output
```
