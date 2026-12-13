# Application workflow

## Generic synthetic demo

Open the local Streamlit interface from the [reproduction guide](reproduce.md). The demo accepts a prepared demand CSV or a mapped joined session extract. Its canonical demand columns are `location_id`, `bucket_start` and `demand_units`.

1. On **Home**, select the input mode and use the included synthetic sample or supply a compatible dataset.
2. Review the operating calendar, role requirements and shift constraints. Start with the included planning configuration.
3. Select **Evaluate and select model**, then **Create forecast and staffing plan**.
4. Review role coverage and recommended shifts on **Staffing plan**. Download the Excel staffing schedule for human review.

[Demo data preparation](demo/data_prep_workflow.md) · [Demo forecasting](demo/forecasting_evaluation.md) · [Demo scheduling](demo/scheduling_methodology.md)

## Completed client workflow

The original desktop application takes an independently prepared registration history and runs a four-week quantile forecast. It displays alternative trainer plans and supports manager-reviewed weekly revisions. The original application and its records remain separate from this repository demonstration. [Research input contract](client_data_contract.md) · [Research optimization](scheduling_methodology.md)
