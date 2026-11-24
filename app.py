"""Local Streamlit interface for the workforce planning workflow."""
from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
SAVED_CONFIG_DIR = ROOT / "configs" / "saved"
COFFEE_SHOP_DEMO_PATH = ROOT / "data" / "sample" / "coffee_shop_sales.xlsx"
SAMPLE_DEMAND = ROOT / "data" / "sample" / "synthetic_demand_16_weeks.csv"
INPUT_MODES = ["Use Coffee Shop demo", "Build demand from a sales or booking export", "Upload ready demand CSV"]
INPUT_MODE_LABELS = {
    "Use Coffee Shop demo": "Run the Coffee Shop demo (no upload)",
    "Build demand from a sales or booking export": "Upload a sales or booking export",
    "Upload ready demand CSV": "Upload a ready-to-use demand file",
}
sys.path.insert(0, str(ROOT / "src"))

from demand_builder import FORMAT_OPTIONS, build_demand, combine_date_and_time, detect_datetime_format, parse_datetime
from forecast_baseline import validate_demand
from forecast_candidates import MODELS, default_models, rolling_backtest_models, score_forecast, select_best_model
from forecast_confidence import CONFIDENCE_LEVELS, apply_confidence
from planning_calendar import outside_operating_hours, staffed_window
from planning_engine.workflow import compare_planning_protection, make_plan, run_planning_workflow, solver_config, write_plan_workbook
from tabular_input import read_uploaded_table


DEFAULT_BACKTEST_SETTINGS = {
    "metric": "wape", "folds": 2, "training_days": 112,
    "evaluation_horizon_days": 7, "forecast_days": 7,
    "confidence_label": "Typical", "models": default_models(),
}


class IncludedSample:
    """Expose the bundled canonical demand example through the upload path."""

    def __init__(self, path: Path):
        self.name = path.name
        self._content = path.read_bytes()

    def getvalue(self) -> bytes:
        return self._content


st.set_page_config(page_title="Workforce Planning", layout="wide")
st.markdown("""
<style>
  :root { --xp-dark:#003399; --xp-blue:#196ee0; --xp-sky:#4faeff; --xp-border:#7f9db9; }
  .stApp { background:linear-gradient(180deg,#dceeff 0,#f5fbff 220px,#eef6ff 100%); font-family:Tahoma,"MS Sans Serif",Verdana,sans-serif; color:#1e2d4d; }
  button,input,textarea,[data-baseweb] { font-family:Tahoma,"MS Sans Serif",Verdana,sans-serif; }
  [data-testid="stHeader"] { background:linear-gradient(90deg,var(--xp-dark),var(--xp-blue) 62%,var(--xp-sky)); border-bottom:2px solid #002b88; }
  [data-testid="stHeader"] * { color:white !important; }
  [data-testid="stSidebar"] { background:linear-gradient(180deg,#ecf6ff,#d7eafd); border-right:1px solid var(--xp-border); }
  .xp-titlebar { background:linear-gradient(90deg,var(--xp-dark),var(--xp-blue) 68%,var(--xp-sky)); border:2px solid var(--xp-dark); border-radius:7px 7px 0 0; box-shadow:0 2px 5px #789; color:white; padding:1rem 1.25rem; margin:.25rem 0 1rem; }
  .xp-titlebar h1 { color:white; font-size:1.6rem; margin:0; }.xp-titlebar p { color:#eef7ff; margin:.25rem 0 0; }
  [data-testid="stVerticalBlockBorderWrapper"], [data-testid="stMetric"], [data-testid="stDataFrame"] { background:rgba(255,255,255,.9); border:1px solid var(--xp-border); border-radius:4px; box-shadow:inset 0 1px white,0 1px 2px #b7c9d9; }
  [data-testid="stMetric"] { padding:.7rem; }
  .stButton > button,.stDownloadButton > button { background:linear-gradient(#fff,#c7e3ff 48%,#8bc1f5 52%,#5da4df); border:1px solid #1b5eaa; border-radius:4px; box-shadow:inset 0 1px white,0 1px 2px #8aa8c4; color:#08275d; font-family:Tahoma,Verdana,sans-serif; font-weight:700; }
  .stButton > button:hover,.stDownloadButton > button:hover { background:linear-gradient(#fff,#dff0ff 45%,#9cd2ff 55%,#6baee6); border-color:#004a9b; }
  h2,h3 { color:#003c94; border-bottom:2px solid #9ec8ef; padding-bottom:.25rem; }
  [data-testid="stAlert"],[data-testid="stExpander"] { border:1px solid var(--xp-border); border-radius:4px; box-shadow:inset 0 1px white; }
  div[data-baseweb="select"] > div,[data-baseweb="input"] > div { border-color:var(--xp-border); background:white; }
</style>
<div class="xp-titlebar"><h1>Workforce Planning</h1><p>Forecast demand, compare models, and create a staffing plan.</p></div>
""", unsafe_allow_html=True)


def default_config() -> dict:
    return json.loads((ROOT / "configs" / "coffee_shop_demo.json").read_text(encoding="utf-8"))


def saved_config_paths() -> list[Path]:
    return sorted(SAVED_CONFIG_DIR.glob("*.json")) if SAVED_CONFIG_DIR.exists() else []


def selected_index(options: list, selected: object) -> int:
    """Return a safe Streamlit selectbox index for a saved choice."""
    return options.index(selected) if selected in options else 0


def preferred_input_mode(config: dict) -> str:
    """Choose the source screen described by a loaded configuration."""
    if config.get("data_source", {}).get("id") == "coffee_shop_sales":
        return "Use Coffee Shop demo"
    if config.get("input_mapping", {}).get("mode") == "canonical_demand":
        return "Upload ready demand CSV"
    return "Build demand from a sales or booking export"


def normalized_backtest_settings(config: dict) -> dict:
    """Keep saved forecast controls valid when a configuration predates them."""
    settings = {**DEFAULT_BACKTEST_SETTINGS, **config.get("backtest_settings", {})}
    settings["metric"] = settings["metric"] if settings["metric"] in {"mae", "wape"} else "wape"
    settings["confidence_label"] = (settings["confidence_label"]
                                    if settings["confidence_label"] in CONFIDENCE_LEVELS else "Typical")
    settings["models"] = [name for name in settings.get("models", []) if name in MODELS] or default_models()
    return settings


ROLE_FIELDS = ["name", "hourly_cost", "maximum_headcount", "rule_type", "minimum_headcount",
               "demand_units_per_worker", "threshold"]


def role_definition_map(config: dict) -> dict[str, dict]:
    """Read the stable role map, or migrate legacy role/rule lists for display."""
    definitions = config.get("role_definitions")
    if isinstance(definitions, dict):
        return {str(key): dict(value) for key, value in definitions.items()}
    rules_by_role = {str(rule.get("role_id", "")).strip(): rule for rule in config.get("coverage_rules", [])}
    return {f"role_{index}": {"name": role.get("role_id"), "hourly_cost": role.get("hourly_cost"),
            "maximum_headcount": role.get("maximum_headcount"),
            "rule_type": rules_by_role.get(str(role.get("role_id", "")).strip(), {}).get("type", "static"),
            "minimum_headcount": rules_by_role.get(str(role.get("role_id", "")).strip(), {}).get("minimum_headcount", 0),
            "demand_units_per_worker": rules_by_role.get(str(role.get("role_id", "")).strip(), {}).get("demand_units_per_worker"),
            "threshold": rules_by_role.get(str(role.get("role_id", "")).strip(), {}).get("threshold")}
            for index, role in enumerate(config.get("roles", []), start=1)}


def role_rows(config: dict) -> list[dict]:
    return [{field: definition.get(field) for field in ROLE_FIELDS}
            for definition in role_definition_map(config).values()]


@st.cache_data(show_spinner="Reading uploaded file…")
def cached_uploaded_table(name: str, content: bytes, text_columns: bool) -> pd.DataFrame:
    """Read each uploaded file once while its contents stay unchanged."""
    dtype = str if text_columns else {"location_id": "string"}
    return read_uploaded_table(name, content, dtype=dtype)


@st.cache_data(show_spinner="Loading Coffee Shop demoâ€¦")
def cached_coffee_shop_demo() -> pd.DataFrame:
    """Load the bundled workbook once per app session."""
    if not COFFEE_SHOP_DEMO_PATH.exists():
        raise FileNotFoundError("The bundled Coffee Shop demo file is missing.")
    return read_uploaded_table(COFFEE_SHOP_DEMO_PATH.name, COFFEE_SHOP_DEMO_PATH.read_bytes(), dtype=str)


def build_configured_demand(raw: pd.DataFrame, config: dict) -> dict:
    """Apply the reusable raw-export mapping stored in a configuration."""
    mapping = config.get("input_mapping", {})
    if mapping.get("mode") != "raw_export":
        raise ValueError("This configuration needs a raw-export input mapping.")
    return build_demand(
        raw, mapping.get("timestamp_column"), int(config["bucket_minutes"]), config,
        mapping.get("location_column"), mapping.get("quantity_column"),
        mapping.get("default_location", "main_location"),
        mapping.get("datetime_format", "Auto-detect mixed formats"),
        bool(mapping.get("day_first", False)), mapping.get("time_column"),
    )


def configuration_summary(config: dict) -> str:
    config = solver_config(config)
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    hours_by_window = {}
    for day, window in config["operating_hours"].items():
        if window and int(day) not in config.get("closed_weekdays", []):
            hours_by_window.setdefault(window, []).append(day_names[int(day)])
    hours_text = "; ".join(f"{', '.join(days)} {window}" for window, days in hours_by_window.items())
    static_roles = [rule["role_id"] for rule in config.get("coverage_rules", [])
                    if rule.get("type") == "static" and int(rule.get("minimum_headcount", 0)) > 0]
    summary = f"Regular hours: {hours_text or 'no regular days'}; {config['bucket_minutes']}-minute planning buckets."
    if static_roles:
        summary += f" {', '.join(static_roles)} required throughout open hours."
    if config.get("fixed_coverage_windows"):
        summary += f" {len(config['fixed_coverage_windows'])} fixed coverage window(s)."
    return summary


def daily_grid(forecast: pd.DataFrame, coverage: pd.DataFrame, shifts: pd.DataFrame,
               location_id: str, day: pd.Timestamp, shortages: pd.DataFrame | None = None) -> pd.DataFrame:
    """Display active workers and the solved coverage ledger for a location and day."""
    keys = ["location_id", "bucket_start"]
    detail = coverage[(coverage["location_id"].eq(location_id)) & (coverage["bucket_start"].dt.normalize().eq(day))]
    slots, counts = [], defaultdict(int)
    subset = shifts[(shifts["location_id"].eq(location_id)) & (shifts["coverage_start"].dt.normalize().eq(day))]
    for shift in subset.sort_values(["coverage_start", "role_id"]).itertuples(index=False):
        for _ in range(int(shift.headcount)):
            counts[shift.role_id] += 1
            slots.append((f"{shift.role_id} {counts[shift.role_id]}", shift.role_id, shift.coverage_start, shift.coverage_end))
    stats = detail.groupby(keys, as_index=False).agg(
        required=("required_headcount", "sum"), scheduled=("scheduled_headcount", "sum"), shortage=("shortage_headcount", "sum")
    ).merge(forecast[keys + ["prediction"]], on=keys, how="left", validate="one_to_one")
    if shortages is not None:
        stats = stats.merge(shortages[keys + ["fixed_shortage_slots", "uncovered_worker_slots"]], on=keys, validate="one_to_one")
    rows = []
    for item in stats.sort_values("bucket_start").itertuples(index=False):
        row = {"Time": item.bucket_start.strftime("%I:%M %p").lstrip("0")}
        for label, role, start, end in slots:
            row[label] = role if start <= item.bucket_start < end else ""
        row.update({"Ordinary required workers": item.required, "Scheduled workers": item.scheduled,
                    "Ordinary shortage": item.shortage})
        if shortages is not None:
            row.update({"Fixed-window shortage slots": item.fixed_shortage_slots, "Uncovered worker-slots": item.uncovered_worker_slots})
        row["Raw forecast"] = item.prediction
        rows.append(row)
    return pd.DataFrame(rows)


def configuration_form(base: dict, revision: int, locations: list[str] | None = None) -> dict:
    """Expose the reusable planning JSON as manager-facing controls."""
    def has_role_name(value: object) -> bool:
        """Treat empty editor cells (including pandas NaN) as no role."""
        return pd.notna(value) and bool(str(value).strip())

    with st.expander("Planning configuration", expanded=True):
        st.caption("These settings control the forecast calendar and staffing optimizer. Hover over labels for definitions.")
        basics = st.columns(3)
        bucket = basics[0].selectbox("Bucket minutes", [15, 30, 60], index=[15, 30, 60].index(int(base["bucket_minutes"])), help="Smallest demand and staffing time interval.", key=f"bucket_{revision}")
        shift_defaults = base.get("shift_constraints", {})
        pre_shift_buffer = basics[1].number_input("Paid time before each shift", min_value=0, value=int(shift_defaults.get("pre_shift_buffer_minutes", base.get("setup_buffer_minutes", 15))), help="Paid preparation or handoff time added before every shift. It does not cover demand, but it adds labor hours to the plan.", key=f"pre_shift_buffer_{revision}")
        post_shift_buffer = basics[2].number_input("Paid time after each shift", min_value=0, value=int(shift_defaults.get("post_shift_buffer_minutes", base.get("cleanup_buffer_minutes", 15))), help="Paid cleanup, closeout, or handoff time added after every shift. It does not cover demand, but it adds labor hours to the plan.", key=f"post_shift_buffer_{revision}")
        st.caption("Why this matters: each separate shift includes this paid time. The planner weighs that cost against coverage needs, so it may prefer fewer, longer shifts when that better reflects how your business operates.")
        with st.expander("How paid shift time affects the plan"):
            added_hours = (int(pre_shift_buffer) + int(post_shift_buffer)) / 60
            st.write(f"A 4-hour coverage shift costs {4 + added_hours:.1f} paid hours with these settings. Two separate 2-hour coverage shifts cost {4 + 2 * added_hours:.1f} paid hours because preparation and closeout occur twice.")
            st.caption("The added time is paid but does not satisfy customer or service demand.")
        day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        closed_weekdays = {int(day) for day in base.get("closed_weekdays", [])}
        hours = []
        for day, name in enumerate(day_names):
            opening, closing = base["operating_hours"].get(str(day), "00:00-00:00").split("-")
            hours.append({"Weekday": name, "Open": opening, "Close": closing, "Closed": day in closed_weekdays})
        st.markdown("#### Regular staffing hours")
        hours_frame = st.data_editor(pd.DataFrame(hours), hide_index=True, disabled=["Weekday"], num_rows="fixed", key=f"hours_{revision}",
            column_config={"Open": st.column_config.TextColumn(help="First staffed time bucket on that weekday."), "Close": st.column_config.TextColumn(help="First time after staffing ends, in HH:MM."), "Closed": st.column_config.CheckboxColumn(help="Close every occurrence of this weekday.")})
        open_days = [f"{row.Weekday}: {row.Open}–{row.Close}" for row in hours_frame.itertuples(index=False) if not row.Closed]
        st.caption("Demand is covered only during these hours. Every selected shift also includes the paid before/after time above, which encourages fewer consolidated shifts without treating buffer time as demand coverage. " + " · ".join(open_days))
        st.markdown("#### One-time closures")
        closures = [{"Start date": date, "End date": date} for date in base.get("closed_dates", [])] + [
            {"Start date": item["start"], "End date": item["end"]} for item in base.get("closed_date_ranges", [])
        ]
        closure_frame = st.data_editor(pd.DataFrame(closures, columns=["Start date", "End date"]), num_rows="dynamic", hide_index=True, key=f"closures_{revision}",
            column_config={"Start date": st.column_config.DateColumn(help="Closed date, or the first day of a closure period."), "End date": st.column_config.DateColumn(help="Last closed day. Use the same date for a one-day closure.")})
        st.markdown("#### Holiday and special-hours calendar")
        special_rows = [{"Date": date, "Open": window.split("-")[0], "Close": window.split("-")[1]}
                        for date, window in base.get("special_operating_hours", {}).items()]
        special_hours = st.data_editor(pd.DataFrame(special_rows, columns=["Date", "Open", "Close"]), num_rows="dynamic", hide_index=True, key=f"special_hours_{revision}",
            column_config={"Date": st.column_config.DateColumn(help="Holiday or exception date."), "Open": st.column_config.TextColumn(help="Exception opening time in HH:MM."), "Close": st.column_config.TextColumn(help="Exception closing time in HH:MM.")})
        st.markdown("#### Roles and coverage rules")
        st.caption("Changes apply immediately. Adding or renaming a role refreshes the coverage-rule table below.")
        legacy_config = solver_config(base)
        roles = st.data_editor(pd.DataFrame(legacy_config.get("roles", []), columns=["role_id", "hourly_cost", "maximum_headcount"]), num_rows="dynamic", hide_index=True, key=f"roles_{revision}",
            column_config={"role_id": st.column_config.TextColumn(help="Unique staff role name."), "hourly_cost": st.column_config.NumberColumn(help="Fully loaded hourly cost for this role."), "maximum_headcount": st.column_config.NumberColumn(help="Largest number of this role that can work at one location in the same time bucket. Leave blank for no cap.")})
        role_names = [str(row["role_id"]).strip() for row in roles.to_dict("records") if has_role_name(row.get("role_id"))]
        rule_rows = pd.DataFrame(legacy_config.get("coverage_rules", []), columns=["role_id", "type", "minimum_headcount", "demand_units_per_worker", "threshold"])
        rule_rows = rule_rows[rule_rows["role_id"].astype(str).isin(role_names)].copy()
        for role_name in role_names:
            if role_name not in rule_rows["role_id"].astype(str).tolist():
                rule_rows.loc[len(rule_rows)] = {"role_id": role_name, "type": "static", "minimum_headcount": 0}
        st.caption("A new role receives a zero-headcount static rule. Select its rule type and values before running.")
        rules = st.data_editor(rule_rows, num_rows="dynamic", hide_index=True, key=f"rules_{revision}",
            column_config={"role_id": st.column_config.SelectboxColumn(options=role_names, help="Role affected by this rule."), "type": st.column_config.SelectboxColumn(options=["static", "ratio", "threshold"], help="Static: required every open bucket. Ratio: one worker per demand amount. Threshold: require workers only when demand reaches the value below."), "minimum_headcount": st.column_config.NumberColumn(help="Workers required for static rules, or workers added once the threshold is reached."), "demand_units_per_worker": st.column_config.NumberColumn(help="Demand amount one worker can cover for a ratio rule."), "threshold": st.column_config.NumberColumn(help="Demand amount that turns on a threshold rule. Example: threshold 30 and minimum headcount 2 means two workers when demand is 30 or more.")})
        st.markdown("#### Fixed coverage windows")
        fixed_window_rows = [{key: value for key, value in window.items() if key != "eligible_roles"}
                             for window in base.get("fixed_coverage_windows", [])]
        fixed_windows = st.data_editor(pd.DataFrame(fixed_window_rows, columns=["name", "start", "end", "minimum_headcount"]), num_rows="dynamic", hide_index=True, key=f"fixed_windows_{revision}",
            column_config={"name": st.column_config.TextColumn(help="A clear label, such as Opening or Closing."), "start": st.column_config.TextColumn(help="First covered time in HH:MM."), "end": st.column_config.TextColumn(help="First time after coverage ends, in HH:MM."), "minimum_headcount": st.column_config.NumberColumn(help="Workers required throughout this window.")})
        st.caption("An eligible role may cover this window during its normal shift; it is not counted twice.")
        location_overrides = {} if locations else dict(base.get("location_overrides", {}))
        if locations:
            st.markdown("#### Location-specific overrides")
            selected_locations = st.multiselect("Locations with different hours or coverage rules", locations,
                                                default=[location for location in base.get("location_overrides", {}) if location in locations],
                                                help="Leave a location unselected to use the shared settings above.", key=f"override_locations_{revision}")
            for location_id in selected_locations:
                prior = base.get("location_overrides", {}).get(location_id, {})
                with st.expander(f"Override: {location_id}"):
                    override_hours = st.toggle("Use different staffing hours", value="operating_hours" in prior, key=f"override_hours_{revision}_{location_id}")
                    override_rules = st.toggle("Use different coverage rules", value="coverage_rules" in prior, key=f"override_rules_{revision}_{location_id}")
                    override = {}
                    if override_hours:
                        local_hours = []
                        for day, name in enumerate(day_names):
                            opening, closing = prior.get("operating_hours", {}).get(str(day), f"{hours_frame.iloc[day]['Open']}-{hours_frame.iloc[day]['Close']}").split("-")
                            local_hours.append({"Weekday": name, "Open": opening, "Close": closing, "Closed": day in {int(value) for value in prior.get("closed_weekdays", [])}})
                        local_hours_frame = st.data_editor(pd.DataFrame(local_hours), hide_index=True, disabled=["Weekday"], num_rows="fixed", key=f"override_hours_table_{revision}_{location_id}")
                        override["operating_hours"] = {str(day): f"{row['Open']}-{row['Close']}" for day, row in local_hours_frame.iterrows()}
                        override["closed_weekdays"] = [day for day, row in local_hours_frame.iterrows() if row["Closed"]]
                    if override_rules:
                        local_rules = st.data_editor(pd.DataFrame(prior.get("coverage_rules", rule_rows.to_dict("records")), columns=rule_rows.columns), num_rows="dynamic", hide_index=True, key=f"override_rules_table_{revision}_{location_id}",
                            column_config={"role_id": st.column_config.SelectboxColumn(options=role_names), "type": st.column_config.SelectboxColumn(options=["static", "ratio", "threshold"])})
                        override["coverage_rules"] = [{key: (None if pd.isna(value) else value) for key, value in row.items()}
                                                      for row in local_rules.to_dict("records") if has_role_name(row.get("role_id"))]
                    location_overrides[location_id] = override
        fixed_window_roles = {}
        saved_windows = base.get("fixed_coverage_windows", [])
        for window_index, row in enumerate(fixed_windows.to_dict("records")):
            if not has_role_name(row.get("name")):
                continue
            window_name = str(row["name"]).strip()
            st.markdown(f"**Eligible roles for {window_name}**")
            saved_roles = saved_windows[window_index].get("eligible_roles", []) if window_index < len(saved_windows) else []
            select_col, clear_col, _ = st.columns([1, 1, 5])
            role_keys = [f"fixed_window_role_{revision}_{window_index}_{role}" for role in role_names]
            if select_col.button("Select all", key=f"fixed_window_all_{revision}_{window_index}"):
                for role_key in role_keys:
                    st.session_state[role_key] = True
            if clear_col.button("Clear", key=f"fixed_window_clear_{revision}_{window_index}"):
                for role_key in role_keys:
                    st.session_state[role_key] = False
            selected = []
            checkbox_columns = st.columns(min(4, max(1, len(role_names))))
            for role_index, role in enumerate(role_names):
                role_key = role_keys[role_index]
                if checkbox_columns[role_index % len(checkbox_columns)].checkbox(role, value=role in saved_roles, key=role_key):
                    selected.append(role)
            fixed_window_roles[window_index] = selected
        st.markdown("#### Shift constraints")
        shift = shift_defaults
        shift_cols = st.columns(3)
        minimum_hours = shift_cols[0].number_input("Minimum shift hours", min_value=0.25, value=float(shift.get("minimum_hours", 2)), step=0.25, help="Shortest permitted contiguous scheduled shift.", key=f"min_shift_{revision}")
        maximum_hours = shift_cols[1].number_input("Maximum shift hours", min_value=0.25, value=float(shift.get("maximum_hours", 8)), step=0.25, help="Longest permitted contiguous scheduled shift.", key=f"max_shift_{revision}")
        increment = shift_cols[2].selectbox("Allowed spacing between coverage starts", [15, 30, 60], index=[15, 30, 60].index(int(shift.get("start_increment_minutes", bucket))), help="For example, 30 minutes permits core demand coverage to begin every 30 minutes. Paid before/after time is added outside that coverage window.", key=f"increment_{revision}")
        preview_config = {"operating_hours": {str(day): f"{row['Open']}-{row['Close']}" for day, row in hours_frame.iterrows()}}
        preview_rows = []
        example_week = pd.Timestamp("2026-01-05")
        for day, name in enumerate(day_names):
            if bool(hours_frame.iloc[day]["Closed"]):
                continue
            start, end = staffed_window(example_week + pd.Timedelta(days=day), preview_config)
            minimum_coverage_hours = max(int(bucket) / 60, float(minimum_hours) - (int(pre_shift_buffer) + int(post_shift_buffer)) / 60)
            latest_start = end - pd.Timedelta(hours=minimum_coverage_hours)
            starts = pd.date_range(start.ceil(f"{int(increment)}min"), latest_start, freq=f"{int(increment)}min")
            time_label = lambda value: value.strftime("%I:%M %p").lstrip("0")
            paid_start = start - pd.Timedelta(minutes=int(pre_shift_buffer))
            paid_end = end + pd.Timedelta(minutes=int(post_shift_buffer))
            preview_rows.append({"Weekday": name, "Demand coverage window": f"{time_label(start)}–{time_label(end)}",
                                 "Paid range with buffers": f"{time_label(paid_start)}–{time_label(paid_end)}",
                                 "Allowed coverage starts": ", ".join(time_label(value) for value in starts) or "No start can fit the minimum shift"})
        st.caption("Allowed coverage starts follow the selected spacing. Paid before and after time is added separately and never counts as demand coverage.")
        st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)

    clean_roles = [{key: (None if pd.isna(value) else value) for key, value in row.items()}
                   for row in roles.to_dict("records") if has_role_name(row.get("role_id"))]
    clean_rules = [{key: (None if pd.isna(value) else value) for key, value in row.items()}
                   for row in rules.to_dict("records")
                   if has_role_name(row.get("role_id")) and str(row["role_id"]).strip() in role_names and pd.notna(row.get("type"))]
    clean_fixed_windows = []
    for window_index, row in enumerate(fixed_windows.to_dict("records")):
        if not has_role_name(row.get("name")):
            continue
        eligible = fixed_window_roles.get(window_index, [])
        clean_fixed_windows.append({"name": str(row["name"]).strip(), "start": str(row.get("start", "")).strip(),
                                    "end": str(row.get("end", "")).strip(), "minimum_headcount": row.get("minimum_headcount"),
                                    "eligible_roles": eligible})
    operating_hours = {str(day): f"{row['Open']}-{row['Close']}" for day, row in hours_frame.iterrows()}
    closure_rows = [{"start": pd.Timestamp(row["Start date"]).strftime("%Y-%m-%d"), "end": pd.Timestamp(row["End date"]).strftime("%Y-%m-%d")}
                    for row in closure_frame.to_dict("records") if pd.notna(row.get("Start date")) and pd.notna(row.get("End date"))]
    closed = [row["start"] for row in closure_rows if row["start"] == row["end"]]
    date_ranges = [row for row in closure_rows if row["start"] != row["end"]]
    special = {pd.Timestamp(row["Date"]).strftime("%Y-%m-%d"): f"{row['Open']}-{row['Close']}"
               for row in special_hours.to_dict("records") if pd.notna(row.get("Date")) and str(row.get("Open", "")).strip() and str(row.get("Close", "")).strip()}
    config = dict(base)
    config.pop("role_definitions", None)
    config.pop("setup_buffer_minutes", None)
    config.pop("cleanup_buffer_minutes", None)
    config.update({"bucket_minutes": int(bucket),
                   "operating_hours": operating_hours, "closed_weekdays": [index for index, row in hours_frame.iterrows() if row["Closed"]],
                   "closed_dates": closed, "closed_date_ranges": date_ranges, "special_operating_hours": special,
                   "roles": clean_roles, "coverage_rules": clean_rules, "location_overrides": location_overrides,
                   "fixed_coverage_windows": clean_fixed_windows,
                   "shift_constraints": {"minimum_hours": float(minimum_hours), "maximum_hours": float(maximum_hours), "start_increment_minutes": int(increment),
                                         "pre_shift_buffer_minutes": int(pre_shift_buffer), "post_shift_buffer_minutes": int(post_shift_buffer)}})
    return config


with st.sidebar:
    st.header("Navigation")
    page = st.radio("App pages", ["Home", "Staffing plan", "Forecast review", "Methodology", "Manager tutorial"], label_visibility="collapsed")
    st.divider()
    st.caption("Local planning workspace")

if page == "Home":
    st.subheader("1. Import data")
    saved_paths = saved_config_paths()
    saved_choice = st.selectbox("Saved local configuration", ["Choose a saved configuration"] + [path.stem for path in saved_paths])
    if saved_choice != "Choose a saved configuration" and st.button("Load selected configuration"):
        path = next(path for path in saved_paths if path.stem == saved_choice)
        loaded_config = json.loads(path.read_text(encoding="utf-8"))
        st.session_state.update({"config_seed": loaded_config, "draft_config": loaded_config,
                                 "data_input_mode": preferred_input_mode(loaded_config),
                                 "config_revision": st.session_state.get("config_revision", 0) + 1})
        st.rerun()
    config_upload = st.file_uploader("Load saved configuration", type="json", help="Restores business rules, export mapping, and forecast settings. It never contains uploaded business data.")
    if config_upload:
        signature = (config_upload.name, len(config_upload.getvalue()))
        if signature != st.session_state.get("config_signature"):
            try:
                loaded_config = json.loads(config_upload.getvalue().decode("utf-8"))
                st.session_state.update({"config_seed": loaded_config, "draft_config": loaded_config,
                                         "config_signature": signature, "data_input_mode": preferred_input_mode(loaded_config),
                                         "config_revision": st.session_state.get("config_revision", 0) + 1})
            except json.JSONDecodeError as error:
                st.error(f"Invalid planning configuration: {error}")
                st.stop()
    base = st.session_state.get("draft_config", st.session_state.get("config_seed", default_config()))
    if "data_input_mode" not in st.session_state:
        st.session_state["data_input_mode"] = preferred_input_mode(base)
    st.markdown("### Choose data source")
    st.caption("Select an upload option below to reveal its file picker. The Coffee Shop demo is ready to run without a file.")
    input_mode = st.radio(
        "What would you like to use?", INPUT_MODES, key="data_input_mode",
        format_func=lambda option: INPUT_MODE_LABELS[option],
    )
    uploaded = None
    sales_export = None
    if input_mode == "Upload ready demand CSV":
        uploaded = st.file_uploader("Canonical demand file", type=["csv", "xlsx"], help="Upload a CSV or .xlsx file with location_id, bucket_start, and demand_units. The first Excel worksheet is used.")
        if uploaded is None and SAMPLE_DEMAND.exists() and st.toggle(
                "Use the included synthetic sample (16 weeks, two sites)", key="use_sample_demand",
                help="Generated data with no real records. Turn this off to upload your own file."):
            uploaded = IncludedSample(SAMPLE_DEMAND)
    elif input_mode == "Build demand from a sales or booking export":
        sales_export = st.file_uploader("Sales or booking export", type=["csv", "xlsx"], help="Upload a CSV or .xlsx export. The first Excel worksheet is used.")
    else:
        st.info("Coffee Shop Sales is bundled for this demo. Its saved export mapping and forecast settings are ready to use below.")
    st.caption("Use local business time in all uploaded timestamps. The app does not convert UTC or timestamps from another time zone.")
    if sales_export is not None:
        st.caption("The first read of a new workbook can take a moment; mapping changes reuse the loaded file.")
    uploaded_locations = sorted(st.session_state.get("demand", pd.DataFrame(columns=["location_id"]))["location_id"].astype(str).unique()) if "demand" in st.session_state else []
    if uploaded is not None:
        try:
            uploaded_locations = sorted(cached_uploaded_table(uploaded.name, uploaded.getvalue(), False)["location_id"].dropna().astype(str).unique())
        except (ValueError, pd.errors.ParserError):
            pass
    revision = st.session_state.get("config_revision", 0)
    st.subheader("2. Configure business and staffing")
    config = configuration_form(base, revision, uploaded_locations)
    st.session_state["draft_config"] = config
    st.info(configuration_summary(config))
    backtest_settings = normalized_backtest_settings(config)
    config = {**config, "backtest_settings": backtest_settings}
    st.session_state["draft_config"] = config
    input_mapping = config.get("input_mapping")

    def store_prepared_demand(demand_frame: pd.DataFrame, active_config: dict, signature: tuple) -> None:
        if signature != st.session_state.get("demand_signature"):
            st.session_state["demand_signature"] = signature
            st.session_state.pop("selection", None)
            st.session_state.pop("run", None)
            st.session_state.pop("protection_comparison", None)
        st.session_state["demand"] = demand_frame
        st.session_state["config"] = active_config

    def run_and_store(demand_frame: pd.DataFrame, active_config: dict) -> None:
        progress_bar = st.progress(0, text="Checking demand data")
        try:
            issue_report = outside_operating_hours(demand_frame, active_config)
            if not issue_report.empty:
                st.warning(f"{len(issue_report):,} demand row(s) fall outside configured staffing hours. The run will continue.")
                st.dataframe(issue_report.head(25), use_container_width=True, hide_index=True)
            selection, run = run_planning_workflow(demand_frame, active_config, backtest_settings,
                                                   lambda percent, label: progress_bar.progress(percent, text=label))
            st.session_state["selection"], st.session_state["run"] = selection, run
            st.session_state.pop("protection_comparison", None)
            progress_bar.progress(100, text="Staffing plan complete")
            st.success(f"Selected {selection['model_name']} using lowest {selection['metric'].upper()}. Open Forecast review or Staffing plan to inspect the result.")
        except (ValueError, ImportError, RuntimeError) as error:
            progress_bar.empty()
            st.error(f"Could not run this configuration: {error}")
    if uploaded is not None:
        try:
            demand = validate_demand(cached_uploaded_table(uploaded.name, uploaded.getvalue(), False), int(config["bucket_minutes"]))
            input_mapping = {"mode": "canonical_demand"}
            active_config = {**config, "input_mapping": input_mapping}
            active_config.pop("data_source", None)
            store_prepared_demand(demand, active_config, (uploaded.name, len(uploaded.getvalue()), int(config["bucket_minutes"])))
            st.success(f"Validated {len(demand):,} demand buckets across {demand['location_id'].nunique()} location(s).")
            with st.expander("Preview uploaded demand"):
                st.dataframe(demand.head(20), use_container_width=True, hide_index=True)
        except (ValueError, pd.errors.ParserError) as error:
            st.error(f"Demand file failed validation: {error}")

    if input_mode == "Use Coffee Shop demo":
        try:
            mapping = config.get("input_mapping", {})
            st.caption(f"Ready to run Coffee Shop Sales using {mapping.get('timestamp_column', 'date')} and {mapping.get('time_column', 'time')} with {mapping.get('quantity_column', 'quantity')} summed by store.")
            if st.button("Run Coffee Shop demo", type="primary"):
                raw = cached_coffee_shop_demo()
                active_config = {**config, "data_source": {"kind": "bundled_demo", "id": "coffee_shop_sales"}}
                result = build_configured_demand(raw, active_config)
                if not result["issues"].empty:
                    st.error("The Coffee Shop rows fall outside the configured staffing calendar.")
                    st.dataframe(result["issues"].head(25), use_container_width=True, hide_index=True)
                else:
                    demand = validate_demand(result["demand"], int(active_config["bucket_minutes"]))
                    store_prepared_demand(demand, active_config, ("coffee_shop_sales", COFFEE_SHOP_DEMO_PATH.stat().st_mtime_ns, json.dumps(active_config["input_mapping"], sort_keys=True)))
                    run_and_store(demand, active_config)
        except (ValueError, pd.errors.ParserError, FileNotFoundError) as error:
            st.error(f"Could not load the Coffee Shop demo: {error}")

    if sales_export is not None:
        try:
            raw = cached_uploaded_table(sales_export.name, sales_export.getvalue(), True)
            if raw.empty:
                raise ValueError("The uploaded export has no rows.")
            st.markdown("### Map your export")
            saved_mapping = config.get("input_mapping", {})
            timestamp_column = st.selectbox("Which column has the sale or appointment date and time?", raw.columns.tolist(), index=selected_index(raw.columns.tolist(), saved_mapping.get("timestamp_column")))
            separate_time = st.toggle("My date and time are in separate columns", value=bool(saved_mapping.get("time_column")))
            time_options = [column for column in raw.columns if column != timestamp_column]
            time_column = st.selectbox("Which column has the time?", time_options, index=selected_index(time_options, saved_mapping.get("time_column"))) if separate_time else None
            timestamp_values = raw[timestamp_column] if time_column is None else combine_date_and_time(raw[timestamp_column], raw[time_column])
            detected_format, ambiguous_dates = detect_datetime_format(timestamp_values)
            format_options = list(FORMAT_OPTIONS)
            datetime_format = st.selectbox("Detected date/time format", format_options, index=selected_index(format_options, saved_mapping.get("datetime_format", detected_format)), help="Review the converted examples below before continuing.")
            day_first = False
            if ambiguous_dates:
                st.warning("The sample uses slash dates where both month/day and day/month are possible. Confirm the date order before continuing.")
                day_first = st.radio("How should dates like 03/04/2026 be read?", [False, True], index=selected_index([False, True], bool(saved_mapping.get("day_first", False))), format_func=lambda value: "Month / day / year" if not value else "Day / month / year", horizontal=True)
            preview = pd.DataFrame({"Source value": timestamp_values.head(3), "Converted local time": parse_datetime(timestamp_values.head(3), datetime_format, day_first).astype(str)})
            st.dataframe(preview, hide_index=True, use_container_width=True)
            location_options = ["Use one main location"] + raw.columns.tolist()
            saved_location = saved_mapping.get("location_column") or "Use one main location"
            location_choice = st.selectbox("Location information", location_options, index=selected_index(location_options, saved_location))
            default_location = str(saved_mapping.get("default_location", "main_location"))
            if location_choice == "Use one main location":
                default_location = st.text_input("Main location name", default_location)
            demand_options = ["Count each row", "Sum a quantity column"]
            saved_method = "Sum a quantity column" if saved_mapping.get("demand_measure") == "sum_quantity" else "Count each row"
            demand_method = st.radio("What should demand measure?", demand_options, index=selected_index(demand_options, saved_method), horizontal=True)
            quantity_column = None
            if demand_method == "Sum a quantity column":
                quantity_column = st.selectbox("Which numeric column should be summed?", raw.columns.tolist(), index=selected_index(raw.columns.tolist(), saved_mapping.get("quantity_column")))
            input_mapping = {"mode": "raw_export", "timestamp_column": timestamp_column, "time_column": time_column,
                             "datetime_format": datetime_format, "day_first": bool(day_first),
                             "location_column": None if location_choice == "Use one main location" else location_choice,
                             "default_location": default_location, "demand_measure": "sum_quantity" if quantity_column else "count_rows",
                             "quantity_column": quantity_column}
            st.caption("Example: choose Count each row for transactions or appointments; choose Sum for guest count, item quantity, or service units.")
            if st.button("Build and validate demand file", type="primary"):
                active_config = {**config, "input_mapping": input_mapping}
                active_config.pop("data_source", None)
                result = build_configured_demand(raw, active_config)
                if not result["issues"].empty:
                    st.error("Some sales fall outside the configured staffing calendar. Adjust operating hours or confirm the selected timestamp column, then try again.")
                    st.dataframe(result["issues"].head(25), use_container_width=True, hide_index=True)
                else:
                    demand = validate_demand(result["demand"], int(config["bucket_minutes"]))
                    store_prepared_demand(demand, active_config, (sales_export.name, len(sales_export.getvalue()), json.dumps(input_mapping, sort_keys=True)))
                    st.success(f"Built {len(demand):,} demand buckets. Ignored {result['invalid_rows']:,} invalid source row(s).")
                    st.download_button("Download standardized demand CSV", demand.to_csv(index=False), "standardized_demand.csv", "text/csv")
                    with st.expander("Preview standardized demand"):
                        st.dataframe(demand.head(20), use_container_width=True, hide_index=True)
        except (ValueError, pd.errors.ParserError) as error:
            st.error(f"Could not read the sales export: {error}")

    config_to_save = {**config, "input_mapping": input_mapping} if input_mapping else dict(config)
    if input_mode != "Use Coffee Shop demo":
        config_to_save.pop("data_source", None)
    st.subheader("Save or share setup")
    st.caption("This saves business settings, export mapping, and forecast settings. It never saves uploaded business data or a local file path.")
    save_name = st.text_input("Save this configuration locally as", placeholder="e.g., weekday-cautious-plan")
    if st.button("Save named configuration"):
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", save_name).strip("-_")
        if not safe_name:
            st.error("Enter a configuration name using letters, numbers, hyphens, or underscores.")
        else:
            SAVED_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            (SAVED_CONFIG_DIR / f"{safe_name}.json").write_text(json.dumps(config_to_save, indent=2), encoding="utf-8")
            st.success(f"Saved {safe_name}.json locally.")
    st.download_button("Download configuration", json.dumps(config_to_save, indent=2), "planning_configuration.json", "application/json")

    demand = st.session_state.get("demand")
    if demand is not None and input_mode != "Use Coffee Shop demo":
        st.subheader("4. Run forecast and create plan")
        controls = st.columns(5)
        metric_options = ["wape", "mae"]
        metric = controls[0].selectbox("Metric", metric_options, index=selected_index(metric_options, backtest_settings["metric"]), format_func=str.upper)
        folds = controls[1].number_input("Backtest folds", min_value=1, max_value=12, value=int(backtest_settings["folds"]))
        training_days = controls[2].number_input("Training days", min_value=7, max_value=365, value=int(backtest_settings["training_days"]))
        horizon_days = controls[3].number_input("Future days", min_value=1, max_value=56, value=int(backtest_settings["forecast_days"]))
        confidence_label = controls[4].selectbox("Planning confidence", list(CONFIDENCE_LEVELS), index=selected_index(list(CONFIDENCE_LEVELS), backtest_settings["confidence_label"]), help="Typical uses P50, Cautious P80, and Conservative P90 demand. Quantile HGB provides these levels directly; other models use a backtest-residual adjustment.")
        candidates = st.multiselect("Approved models", list(MODELS), default=backtest_settings["models"])
        if st.button("Evaluate and select model", type="primary") and candidates:
            progress_bar = st.progress(0, text="Checking demand data")
            try:
                issue_report = outside_operating_hours(demand, config)
                if not issue_report.empty:
                    st.warning(f"{len(issue_report):,} demand row(s) fall outside configured staffing hours. The run will continue.")
                    st.dataframe(issue_report.head(25), use_container_width=True, hide_index=True)
                progress_bar.progress(5, text="Preparing comparable evaluation periods")
                def show_backtest_progress(completed, total, model_name, fold, fold_total):
                    percent = 5 + int(90 * completed / total)
                    progress_bar.progress(percent, text=f"Evaluating {model_name} — period {fold} of {fold_total}")

                predictions, scorecard = rolling_backtest_models(demand, candidates, int(backtest_settings["evaluation_horizon_days"]), int(folds), int(training_days), show_backtest_progress, model_parameters=backtest_settings.get("model_parameters", {}))
                progress_bar.progress(97, text="Selecting the best model")
                st.session_state["selection"] = {"model_name": select_best_model(scorecard, metric), "metric": metric,
                    "model_parameters": backtest_settings.get("model_parameters", {}),
                    "scorecard": scorecard, "predictions": predictions, "horizon_days": int(horizon_days), "confidence_label": confidence_label}
                st.session_state.pop("run", None)
                st.session_state.pop("protection_comparison", None)
                progress_bar.progress(100, text="Model selection complete")
            except (ValueError, ImportError) as error:
                progress_bar.empty()
                st.error(f"Could not evaluate candidates: {error}")
        selection = st.session_state.get("selection")
        if selection:
            st.success(f"Selected **{selection['model_name']}** using lowest {selection['metric'].upper()}. Review details on Forecast review.")
            if st.button("Create forecast and staffing plan", type="primary"):
                progress_bar = st.progress(0, text="Creating the selected forecast")
                try:
                    forecast = score_forecast(demand, config, selection["model_name"], selection["horizon_days"], model_parameters=selection.get("model_parameters"))
                    progress_bar.progress(20, text="Applying the selected planning confidence")
                    forecast = apply_confidence(forecast, selection["predictions"], selection["model_name"], selection["confidence_label"])
                    def show_plan_progress(percent, label):
                        progress_bar.progress(20 + int(percent * 0.8), text=label)

                    plan, workbook = make_plan(forecast, config, show_plan_progress)
                    st.session_state["run"] = {"forecast": forecast, "plan": plan, "workbook": workbook}
                    progress_bar.progress(100, text="Staffing plan complete")
                    st.success("Staffing plan created. Open Staffing plan to review the weekly schedule.")
                except (ValueError, ImportError, RuntimeError) as error:
                    progress_bar.empty()
                    st.error(f"Could not create plan: {error}")

    selection = st.session_state.get("selection")
    active_config = st.session_state.get("config", config)
    if demand is not None and selection:
        st.subheader("Compare planning protection")
        st.caption("This holds the selected forecast model fixed and solves three staffing policies: Typical (q50), Cautious (q80), and Conservative (q90). It compares planned cost and coverage; it does not claim a customer wait-time guarantee.")
        if st.button("Compare Typical, Cautious, and Conservative plans"):
            progress_bar = st.progress(0, text="Preparing protection comparison")
            try:
                summary, scenarios = compare_planning_protection(
                    demand, active_config, selection,
                    lambda percent, label: progress_bar.progress(percent, text=label),
                )
                st.session_state["protection_comparison"] = {"summary": summary, "scenarios": scenarios}
                progress_bar.progress(100, text="Protection comparison ready")
            except (ValueError, ImportError, RuntimeError) as error:
                progress_bar.empty()
                st.error(f"Could not compare protection levels: {error}")
        comparison = st.session_state.get("protection_comparison")
        if comparison:
            st.dataframe(comparison["summary"], use_container_width=True, hide_index=True)
            labels = list(comparison["scenarios"])
            chosen_label = st.selectbox("Plan to use", labels, index=selected_index(labels, selection["confidence_label"]))
            if st.button("Use selected protection plan", type="primary"):
                chosen = comparison["scenarios"][chosen_label]
                try:
                    workbook = write_plan_workbook(chosen["forecast"], chosen["plan"])
                    st.session_state["run"] = {"forecast": chosen["forecast"], "plan": chosen["plan"],
                                               "workbook": workbook, "protection_label": chosen_label}
                    st.success(f"Using the {chosen_label} plan. Open Staffing plan to review or download it.")
                except (ValueError, RuntimeError) as error:
                    st.error(f"Could not prepare the selected workbook: {error}")

elif page == "Staffing plan":
    run = st.session_state.get("run")
    if not run:
        st.info("Create a forecast and staffing plan on Home first.")
    else:
        st.subheader("Weekly staffing plan")
        if run.get("protection_label"):
            st.caption(f"Selected planning protection: {run['protection_label']}.")
        plan = run["plan"]
        shortages = plan.get("shortages")
        metrics = st.columns(4)
        metrics[0].metric("Coverage status", plan.get("coverage_status", plan["status"]))
        metrics[1].metric("Weighted shortage", f"{plan['weighted_shortage']:g}")
        if shortages is not None:
            metrics[2].metric("Uncovered worker-slots", plan["uncovered_worker_slots"])
        else:
            st.info("Generate the plan again to see fixed-window and physical shortages for this saved session.")
        metrics[3].metric("Estimated labor cost", f"${plan['estimated_labor_cost']:,.2f}")
        forecast = run["forecast"].copy()
        coverage = plan["coverage"].copy()
        shifts = plan["shifts"].copy()
        for frame, column in ((forecast, "bucket_start"), (coverage, "bucket_start"),
                              (shifts, "coverage_start"), (shifts, "coverage_end")):
            frame[column] = pd.to_datetime(frame[column])
        weeks = sorted(forecast["bucket_start"].dt.to_period("W-SUN").unique())
        selected_week = st.selectbox("Week", weeks, format_func=lambda value: f"Week of {value.start_time:%B %d, %Y}")
        week_days = sorted(forecast[forecast["bucket_start"].dt.to_period("W-SUN").eq(selected_week)]["bucket_start"].dt.normalize().unique())
        for day in week_days:
            st.markdown(f"### {pd.Timestamp(day):%A, %B %d}")
            for location_id in sorted(forecast[forecast["bucket_start"].dt.normalize().eq(day)]["location_id"].unique()):
                st.markdown(f"**{location_id}**")
                st.dataframe(daily_grid(forecast, coverage, shifts, location_id, pd.Timestamp(day), shortages), use_container_width=True, hide_index=True)
        st.download_button("Download Excel staffing schedule", run["workbook"], "staffing_schedule.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

elif page == "Forecast review":
    selection = st.session_state.get("selection")
    if not selection:
        st.info("Evaluate forecast candidates on Home first.")
    else:
        st.subheader("Backtest results")
        st.dataframe(selection["scorecard"], use_container_width=True, hide_index=True)
        calibration_columns = [column for column in selection["scorecard"].columns
                               if column.startswith(("pinball_", "observed_exceedance_", "calibration_gap_"))]
        if calibration_columns:
            st.markdown("### Quantile accuracy and calibration")
            st.caption("Pinball loss measures the accuracy of a direct q50/q80/q90 forecast. Observed exceedance is the share of actual demand above that forecast; targets are 50%, 20%, and 10%, respectively. A calibration gap near zero is best.")
            st.dataframe(selection["scorecard"][["model_name", *calibration_columns]], use_container_width=True, hide_index=True)
        predictions = selection["predictions"].copy(); predictions["bucket_start"] = pd.to_datetime(predictions["bucket_start"])
        location_id = st.selectbox("Location", sorted(predictions["location_id"].unique()))
        selected = predictions[(predictions["location_id"].eq(location_id)) & (predictions["model_name"].eq(selection["model_name"]))]
        st.markdown("### Selected model versus actual demand")
        chart_columns = [column for column in ["actual", "prediction", "prediction_q80", "prediction_q90"] if column in selected]
        st.line_chart(selected.sort_values("bucket_start").set_index("bucket_start")[chart_columns], use_container_width=True)
        st.markdown("### Candidate disagreement")
        pivot = predictions[predictions["location_id"].eq(location_id)].pivot_table(index=["bucket_start", "fold", "actual"], columns="model_name", values="prediction")
        pivot["Prediction spread"] = pivot.max(axis=1) - pivot.min(axis=1)
        st.caption("Largest difference between candidate predictions in the same held-out time bucket.")
        st.dataframe(pivot.reset_index().sort_values("Prediction spread", ascending=False).head(20), use_container_width=True, hide_index=True)

elif page == "Methodology":
    st.subheader("How the planning method works")
    st.write("This tool converts historical local-time demand into a forecast, then creates a role-level staffing plan. It proposes capacity; a manager still reviews the result and assigns named employees.")
    with st.container(border=True):
        st.markdown("### 1. Prepare comparable demand")
        st.write("Sales or booking records are placed into equal time buckets during your operating hours. The result says how much demand occurred at each location and time, including zero-demand open periods.")
    with st.container(border=True):
        st.markdown("### 2. Compare forecasts on unseen history")
        st.write("Each candidate is trained using older days and tested on later days it did not see. The same test periods are used for every model, then the app selects the lowest score for your chosen metric.")
        st.markdown("- **MAE:** average miss per time bucket, in your demand units.\n- **WAPE:** total miss relative to total observed demand; usually the best default for comparing overall volume.")
        st.markdown("- **Pinball loss and calibration:** used only for direct quantile forecasts. They show whether the q80/q90 estimates are both accurate and exceeded about as often as intended.")
        st.markdown("Background: [mean absolute error](https://en.wikipedia.org/wiki/Mean_absolute_error) and [weighted absolute percentage error](https://en.wikipedia.org/wiki/Mean_absolute_percentage_error).")
    with st.container(border=True):
        st.markdown("### Forecast candidates")
        model_columns = st.columns(2)
        with model_columns[0]:
            st.markdown("**Seasonal median**  ")
            st.write("Uses the typical demand at the same weekday and time. It is the transparent benchmark every other model must beat.")
            st.markdown("**Seasonal EWMA**  ")
            st.write("Uses the same recurring pattern, but gives more weight to recent weeks when conditions are changing.")
        with model_columns[1]:
            st.markdown("**Holt-Winters**  ")
            st.write("Learns a baseline, a trend, and a repeating weekly pattern. It falls back to the benchmark when there is too little history.")
            st.markdown("[Learn about exponential smoothing](https://en.wikipedia.org/wiki/Exponential_smoothing).")
            st.markdown("**Histogram gradient boosting**  ")
            st.write("Combines many small decision trees to learn calendar and recent-demand patterns that simple averages can miss.")
            st.markdown("**Quantile histogram gradient boosting**  ")
            st.write("Creates direct typical (q50), cautious (q80), and conservative (q90) demand forecasts. Its conservative levels are checked with pinball loss and observed exceedance rates.")
            st.markdown("[Learn about gradient boosting](https://en.wikipedia.org/wiki/Gradient_boosting) or read the [model documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html).")
    with st.container(border=True):
        st.markdown("### 3. Turn demand into staffing requirements")
        st.write("Rules translate demand into role-level headcount: a constant minimum, one worker per set number of demand units, or an added minimum after a threshold. Typical, Cautious, and Conservative use increasingly protective forecast levels before those rules are applied. Quantile HGB supplies those levels directly; other models use historical forecast misses as a fallback.")
        st.caption("Use Compare planning protection on Home to review q50, q80, and q90 plans side by side before selecting one.")
    with st.container(border=True):
        st.markdown("### 4. Build the least-cost coverage plan")
        st.write("The optimizer first finds the smallest possible shortage. It then holds that shortage level and finds the lowest paid-labor-cost combination of shifts that obeys your hours, role rules, headcount caps, and shift constraints. Paid time before or after a shift raises labor cost but never counts as demand coverage.")
        with st.expander("Technical formulation"):
            st.latex(r"x_{r,s} \in \{0,1,2,\ldots\}: \text{number of role } r \text{ shifts starting at } s")
            st.latex(r"\sum_s a_{t,s}x_{r,s} + u_{r,t} \geq q_{r,t}, \quad u_{r,t} \geq 0")
            st.write("Here, `q` is required headcount, `a` indicates whether a shift covers a time bucket, and `u` is uncovered headcount. Stage 1 minimizes weighted `u`; Stage 2 keeps that best shortage and minimizes paid shift cost. Integer shift counts are what make this a mixed-integer linear program (MILP).")
            st.markdown("Background: [integer programming / MILP](https://en.wikipedia.org/wiki/Integer_programming).")
    with st.container(border=True):
        st.markdown("### Use the output responsibly")
        st.write("Forecasts are planning estimates, not promises. Review closures, special events, labor laws, role qualifications, and employee availability before publishing a final roster. The current output assigns role-level worker slots, not named people.")
    st.caption("The full reproducible reference is in docs/methodology.md in this project.")

elif page == "Manager tutorial":
    st.subheader("Manager tutorial")
    steps = [
        ("1. Build demand from an export", "Choose Build demand from a sales or booking export on Home. Select its timestamp, optional location, and whether to count rows or sum a quantity column. Record timestamps in the business's local time."),
        ("2. Confirm planning rules", "Set operating hours, role costs, coverage rules, and permitted shift lengths in the planning configuration."),
        ("3. Compare forecast candidates", "Upload the demand file on Home and choose WAPE for total-volume accuracy or MAE for per-bucket accuracy."),
        ("4. Review the staffing plan", "Use the weekly plan to examine coverage, shortage, cost, and every scheduled worker slot before assigning named employees."),
        ("5. Export and adjust", "Download the Excel schedule for review. Add employee availability later to turn this capacity plan into named assignments."),
    ]
    for heading, body in steps:
        with st.container(border=True):
            st.markdown(f"### {heading}")
            st.write(body)
