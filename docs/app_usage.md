# Local app

The first app release accepts a validated, canonical demand CSV. It does not
execute uploaded scripts or perform vendor-specific cleaning.

Required demand columns:

```text
location_id,bucket_start,demand_units
```

Run locally:

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Use the sample demand file at `data/sample/synthetic_demand_16_weeks.csv` and
the included planning configuration, or upload a compatible JSON configuration
with operating hours, roles, coverage rules, and shift constraints.
