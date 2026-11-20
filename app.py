"""Streamlit interface for the workforce planning workflow.

Run with:  streamlit run app.py
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from collections import defaultdict
from html import escape
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
SAVED_CONFIG_DIR = ROOT / "configs" / "saved"
sys.path.insert(0, str(ROOT / "src"))

from coverage_rules import compile_fixed_coverage, compile_requirements, load_role_config
from demand_builder import FORMAT_OPTIONS, build_demand, detect_datetime_format, parse_datetime
from forecast_baseline import validate_demand
from forecast_candidates import MODELS, rolling_backtest_models, score_forecast, select_best_model
from forecast_confidence import CONFIDENCE_LEVELS, apply_confidence
from planning_calendar import outside_operating_hours, staffed_window
from schedule_workbook import write_schedule_workbook
from staffing_optimizer import ShiftConstraints, optimize
from tabular_input import read_uploaded_table


SAMPLE_DEMAND = ROOT / "data" / "sample" / "synthetic_demand_16_weeks.csv"


class IncludedSample:
    """Stands in for an uploaded file so visitors can try the app in one click."""

    def __init__(self, path: Path):
        self.name = path.name
        self._content = path.read_bytes()

    def getvalue(self) -> bytes:
        return self._content


st.set_page_config(page_title="Workforce Planning", page_icon="🗓️", layout="wide", initial_sidebar_state="expanded")

# ----------------------------------------------------------------------------- design system
# Calm operations palette: slate ink, one teal action colour, amber reserved for gaps.
INK, MUTED, LINE = "#0f172a", "#5b6475", "#e3e7ee"
TEAL, TEAL_SOFT, AMBER, INDIGO, ROSE = "#0f766e", "#e6f2f1", "#c2410c", "#4f46e5", "#be185d"
ROLE_COLOURS = [TEAL, INDIGO, "#b45309", ROSE, "#0369a1", "#6d28d9"]
MODEL_SHORT = {"seasonal_median": "Seasonal median", "seasonal_ewma": "Recent-weighted",
               "holt_winters": "Holt-Winters", "hist_gradient_boosting": "Gradient boosting"}
MODEL_LABELS = {"seasonal_median": "Seasonal median (benchmark)", "seasonal_ewma": "Recent-weighted average",
                "holt_winters": "Holt-Winters", "hist_gradient_boosting": "Gradient boosting"}
PAGES = ["Home", "Staffing plan", "Forecast review", "Methodology", "Manager tutorial"]

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
:root { --ink:#0f172a; --muted:#5b6475; --line:#e3e7ee; --surface:#ffffff; --canvas:#f5f7fa;
        --teal:#0f766e; --teal-soft:#e6f2f1; --amber:#c2410c; --amber-soft:#fff4ec; }
html, body, .stApp, button, input, textarea, [data-baseweb] { font-family:'Inter', -apple-system, 'Segoe UI', Roboto, sans-serif; }
.stApp { background:var(--canvas); color:var(--ink); }
[data-testid="stHeader"] { background:rgba(245,247,250,.85); backdrop-filter:blur(6px); }
.block-container { max-width:1200px; padding-top:2.4rem; padding-bottom:4rem; }
h1, h2, h3, h4 { color:var(--ink); letter-spacing:-.015em; }
h3 { font-size:1.08rem !important; font-weight:650 !important; }
h4 { font-size:.95rem !important; font-weight:650 !important; margin-top:.6rem !important; }
.stMarkdown p, .stCaption p { line-height:1.55; }

/* Sidebar as product navigation */
[data-testid="stSidebar"] { background:var(--surface); border-right:1px solid var(--line); }
[data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [data-testid="stRadio"] > div, [data-testid="stSidebar"] div[role="radiogroup"] { width:100%; }
[data-testid="stSidebar"] div[role="radiogroup"] { gap:2px; }
[data-testid="stSidebar"] div[role="radiogroup"] label { width:100%; padding:9px 12px; border-radius:8px; margin:0; transition:background .12s; }
[data-testid="stSidebar"] div[role="radiogroup"] label:hover { background:#f1f4f8; }
[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) { background:var(--teal-soft); }
[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) p { color:var(--teal) !important; font-weight:650; }
[data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child { display:none; }
[data-testid="stSidebar"] div[role="radiogroup"] p { font-size:.93rem; color:#334155; }

/* Surfaces */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) { border-radius:14px; }
div[data-testid="stVerticalBlockBorderWrapper"] { background:var(--surface); border-color:var(--line) !important; }
[data-testid="stExpander"] details { background:var(--surface); border:1px solid var(--line); border-radius:10px; }
[data-testid="stExpander"] summary p { font-weight:600; }
[data-testid="stMetric"] { background:var(--surface); border:1px solid var(--line); border-radius:12px; padding:14px 16px; }
[data-testid="stMetricLabel"] p { color:var(--muted); font-size:.8rem; font-weight:500; }
[data-testid="stMetricValue"] { font-size:1.55rem; font-weight:650; color:var(--ink); font-variant-numeric:tabular-nums; }
[data-testid="stDataFrame"], [data-testid="stDataEditor"] { border:1px solid var(--line); border-radius:10px; overflow:hidden; }
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button { border-radius:8px; font-weight:600; padding:.45rem 1rem; }
.stButton > button:focus-visible, .stDownloadButton > button:focus-visible { outline:2px solid var(--teal); outline-offset:2px; }
[data-testid="stAlert"] { border-radius:10px; }
.stTabs [data-baseweb="tab-list"] { gap:4px; border-bottom:1px solid var(--line); }
.stTabs [data-baseweb="tab"] { padding:8px 12px; font-weight:550; }

/* Page and section headings */
.wp-head { margin:0 0 1.2rem; }
.wp-eyebrow { font-size:.72rem; font-weight:700; letter-spacing:.12em; text-transform:uppercase; color:var(--teal); margin-bottom:.35rem; }
.wp-title { font-size:1.85rem !important; font-weight:700; letter-spacing:-.025em; margin:0 !important; padding:0 !important; color:var(--ink); line-height:1.2 !important; }
.wp-sub { color:var(--muted); font-size:.98rem; margin:.4rem 0 0; max-width:760px; }
.wp-brand { display:flex; gap:10px; align-items:center; margin:.2rem 0 1rem; }
.wp-logo { width:34px; height:34px; border-radius:9px; background:var(--teal); display:grid; place-items:center; color:#fff; font-weight:700; font-size:.95rem; }
.wp-brand b { display:block; font-size:.98rem; color:var(--ink); }
.wp-brand span { font-size:.78rem; color:var(--muted); }
.wp-section { display:flex; gap:12px; align-items:flex-start; margin:.1rem 0 .6rem; }
.wp-num { flex:0 0 28px; height:28px; border-radius:50%; display:grid; place-items:center; font-weight:700; font-size:.85rem; background:#eef1f5; color:#475569; }
.wp-num.done { background:var(--teal); color:#fff; }
.wp-num.current { background:#fff; color:var(--teal); box-shadow:inset 0 0 0 2px var(--teal); }
.wp-section h3 { margin:0 !important; padding:0 !important; font-size:1.12rem !important; }
.wp-section p { margin:.15rem 0 0; color:var(--muted); font-size:.9rem; }

/* Step tracker */
.wp-steps { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:8px; margin:0 0 1.4rem; }
.wp-step { background:var(--surface); border:1px solid var(--line); border-radius:10px; padding:10px 12px; display:flex; gap:10px; align-items:center; min-width:0; }
.wp-step .wp-num { flex-basis:24px; height:24px; font-size:.76rem; }
.wp-step b { font-size:.84rem; color:var(--ink); font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.wp-step small { display:block; font-size:.74rem; color:var(--muted); }
.wp-step.current { border-color:var(--teal); box-shadow:0 0 0 3px rgba(15,118,110,.08); }
@media (max-width: 760px) { .wp-steps { grid-template-columns:repeat(2, minmax(0,1fr)); } }

/* Status list, chips, cards */
.wp-status { display:flex; flex-direction:column; gap:10px; margin-top:.4rem; }
.wp-status-row { display:flex; gap:10px; align-items:flex-start; }
.wp-dot { width:8px; height:8px; border-radius:50%; margin-top:.42rem; background:#cbd2dc; flex:0 0 8px; }
.wp-dot.on { background:var(--teal); }
.wp-status-row b { display:block; font-size:.8rem; color:var(--ink); font-weight:600; }
.wp-status-row span { font-size:.78rem; color:var(--muted); }
.wp-label { font-size:.72rem; font-weight:700; letter-spacing:.1em; text-transform:uppercase; color:#94a3b8; margin:.2rem 0 .3rem; }
.wp-chips { display:flex; flex-wrap:wrap; gap:6px; margin:.2rem 0 .4rem; }
.wp-chip { display:inline-flex; align-items:center; gap:6px; background:#f1f4f8; border:1px solid var(--line); color:#334155; border-radius:999px; padding:4px 10px; font-size:.8rem; }
.wp-chip.ok { background:var(--teal-soft); border-color:#b9dcd8; color:var(--teal); font-weight:600; }
.wp-chip.warn { background:var(--amber-soft); border-color:#f6cfb5; color:var(--amber); font-weight:600; }
.wp-result { display:flex; justify-content:space-between; gap:16px; align-items:center; background:var(--teal-soft); border:1px solid #b9dcd8; border-radius:12px; padding:14px 16px; margin:.6rem 0; }
.wp-result b { color:var(--ink); }
.wp-result span { color:#285e5a; font-size:.88rem; }
.wp-empty { text-align:center; background:var(--surface); border:1px dashed #cdd4de; border-radius:14px; padding:44px 24px; margin:1rem 0; }
.wp-empty h3 { margin:.2rem 0 .3rem !important; }
.wp-empty p { color:var(--muted); margin:0 auto; max-width:460px; }
.wp-tutorial { display:flex; gap:14px; align-items:flex-start; }
.wp-card-title { font-size:.95rem; font-weight:650; color:var(--ink); margin:.1rem 0 .5rem; }
.wp-tutorial { padding-bottom:.35rem; }
.stMultiSelect [data-baseweb="tag"] { max-width:none !important; }
.stMultiSelect [data-baseweb="tag"] span { max-width:none !important; overflow:visible !important; text-overflow:clip !important; }
.wp-tutorial p { margin:.2rem 0 0; color:#334155; }
</style>
""", unsafe_allow_html=True)


def go(page: str) -> None:
    st.session_state["nav"] = page


def page_header(eyebrow: str, title: str, subtitle: str = "") -> None:
    sub = f'<p class="wp-sub">{escape(subtitle)}</p>' if subtitle else ""
    st.markdown(f'<div class="wp-head"><div class="wp-eyebrow">{escape(eyebrow)}</div>'
                f'<h1 class="wp-title">{escape(title)}</h1>{sub}</div>', unsafe_allow_html=True)


def section_html(number: int, title: str, subtitle: str, state: str) -> str:
    badge = "✓" if state == "done" else str(number)
    return (f'<div class="wp-section"><div class="wp-num {state}">{badge}</div><div>'
                f'<h3>{escape(title)}</h3><p>{escape(subtitle)}</p></div></div>')


def progress_flags() -> tuple[bool, bool, bool]:
    return (st.session_state.get("demand") is not None, bool(st.session_state.get("selection")),
            bool(st.session_state.get("run")))


def step_states() -> list[str]:
    has_demand, has_model, has_plan = progress_flags()
    done = [has_demand, has_demand, has_model, has_plan]
    states, current_given = [], False
    for finished in done:
        if finished:
            states.append("done")
        elif not current_given:
            states.append("current"); current_given = True
        else:
            states.append("todo")
    return states


def step_tracker_html() -> str:
    labels = [("Import demand", "Upload or use the sample"), ("Business rules", "Hours, roles, shifts"),
              ("Forecast", "Compare and choose a model"), ("Staffing plan", "Shifts and Excel schedule")]
    cells = []
    for index, ((title, hint), state) in enumerate(zip(labels, step_states()), start=1):
        badge = "✓" if state == "done" else str(index)
        cells.append(f'<div class="wp-step {state}"><div class="wp-num {state}">{badge}</div>'
                     f'<div style="min-width:0"><b>{title}</b><small>{hint}</small></div></div>')
    return '<div class="wp-steps">' + "".join(cells) + "</div>"


def model_label(name: str) -> str:
    return MODEL_LABELS.get(name, name.replace("_", " ").capitalize())


def sidebar_status() -> None:
    demand = st.session_state.get("demand")
    selection = st.session_state.get("selection")
    run = st.session_state.get("run")
    rows = [
        ("Demand data", f"{len(demand):,} time buckets · {demand['location_id'].nunique()} location(s)" if demand is not None else "Not loaded yet", demand is not None),
        ("Forecast model", model_label(selection["model_name"]) if selection else "Not chosen yet", bool(selection)),
        ("Staffing plan", f"${run['plan']['estimated_labor_cost']:,.0f} estimated labor" if run else "Not built yet", bool(run)),
    ]
    html = '<div class="wp-label">This session</div><div class="wp-status">'
    for title, detail, on in rows:
        html += (f'<div class="wp-status-row"><div class="wp-dot {"on" if on else ""}"></div>'
                 f'<div><b>{title}</b><span>{escape(detail)}</span></div></div>')
    st.markdown(html + "</div>", unsafe_allow_html=True)


def empty_state(title: str, body: str, action: str | None = None, target: str = "Home") -> None:
    st.markdown(f'<div class="wp-empty"><h3>{escape(title)}</h3><p>{escape(body)}</p></div>', unsafe_allow_html=True)
    if action:
        _, middle, _ = st.columns([2, 1.2, 2])
        middle.button(action, type="primary", on_click=go, args=(target,), use_container_width=True)


def chart_theme(chart):
    return (chart.configure_view(strokeWidth=0)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor="#edf0f4", domainColor=LINE,
                            tickColor=LINE, labelFont="Inter", titleFont="Inter", labelFontSize=11, titleFontSize=11,
                            titleFontWeight=500)
            .configure_legend(labelColor="#334155", titleColor=MUTED, labelFont="Inter", titleFont="Inter",
                              orient="top", direction="horizontal", title=None, labelFontSize=12)
            .configure_title(font="Inter", color=INK, fontSize=13, fontWeight=600, anchor="start"))


def guess_column(columns, hints) -> object:
    """First column whose name contains one of the hints, so mapping starts from a sensible default."""
    for hint in hints:
        for column in columns:
            if hint in str(column).casefold():
                return column
    return None


def card_title(text: str) -> None:
    st.markdown(f'<div class="wp-card-title">{escape(text)}</div>', unsafe_allow_html=True)


def pick_one(label: str, options: list, format_func, key: str):
    """Segmented control where available (Streamlit 1.40+), otherwise a horizontal radio."""
    if hasattr(st, "segmented_control"):
        choice = st.segmented_control(label, options, format_func=format_func, default=options[0], key=key)
        return choice if choice is not None else options[0]
    return st.radio(label, options, horizontal=True, format_func=format_func, key=key)


def time_label(value) -> str:
    stamp = pd.Timestamp(value)
    return f"{stamp.hour % 12 or 12}:{stamp.minute:02d} {'AM' if stamp.hour < 12 else 'PM'}"


def default_config() -> dict:
    return json.loads((ROOT / "configs" / "sample_business.json").read_text(encoding="utf-8"))


def saved_config_paths() -> list[Path]:
    return sorted(SAVED_CONFIG_DIR.glob("*.json")) if SAVED_CONFIG_DIR.exists() else []


def selected_index(options: list, selected: object) -> int:
    """Return a safe Streamlit selectbox index for a saved choice."""
    return options.index(selected) if selected in options else 0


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


def solver_config(config: dict) -> dict:
    """Translate the manager-facing role table into the optimizer's established schema."""
    result = dict(config)
    definitions = config.get("role_definitions")
    if not isinstance(definitions, dict):
        return result
    roles, rules = [], []
    for definition in definitions.values():
        name = str(definition.get("name", "")).strip()
        if not name:
            continue
        roles.append({"role_id": name, "hourly_cost": definition.get("hourly_cost"),
                      "maximum_headcount": definition.get("maximum_headcount")})
        rules.append({"role_id": name, "type": definition.get("rule_type", "static"),
                      "minimum_headcount": definition.get("minimum_headcount"),
                      "demand_units_per_worker": definition.get("demand_units_per_worker"),
                      "threshold": definition.get("threshold")})
    result["roles"], result["coverage_rules"] = roles, rules
    return result


@st.cache_data(show_spinner="Reading uploaded file…")
def cached_uploaded_table(name: str, content: bytes, text_columns: bool) -> pd.DataFrame:
    """Read each uploaded file once while its contents stay unchanged."""
    dtype = str if text_columns else {"location_id": "string"}
    return read_uploaded_table(name, content, dtype=dtype)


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


def make_plan(forecast: pd.DataFrame, config: dict, progress=None) -> tuple[dict, bytes]:
    with tempfile.TemporaryDirectory() as temp:
        if progress:
            progress(10, "Preparing staffing requirements")
        config_path = Path(temp) / "config.json"
        config_path.write_text(json.dumps(solver_config(config)), encoding="utf-8")
        roles, rules = load_role_config(config_path)
        requirements = compile_requirements(forecast, roles, rules, config.get("location_overrides"))
        fixed_coverage = compile_fixed_coverage(forecast, config.get("fixed_coverage_windows", []), roles)
        if progress:
            progress(40, "Solving the staffing plan")
        shift = config.get("shift_constraints", {})
        result = optimize(requirements, ShiftConstraints(
            bucket_minutes=int(config["bucket_minutes"]), minimum_hours=float(shift.get("minimum_hours", 2)),
            maximum_hours=float(shift.get("maximum_hours", 8)), start_increment_minutes=int(shift.get("start_increment_minutes", config["bucket_minutes"])),
            pre_shift_buffer_minutes=int(shift.get("pre_shift_buffer_minutes", 0)), post_shift_buffer_minutes=int(shift.get("post_shift_buffer_minutes", 0)),
        ), fixed_coverage)
        if progress:
            progress(85, "Writing the Excel schedule")
        workbook_path = Path(temp) / "staffing_schedule.xlsx"
        write_schedule_workbook(workbook_path, forecast, result["coverage"], result["shifts"])
        if progress:
            progress(100, "Staffing plan ready")
        plan = {"status": result["status"], "weighted_shortage": result["weighted_shortage"],
                "estimated_labor_cost": float(result["shifts"].get("estimated_labor_cost", pd.Series(dtype=float)).sum()),
                "coverage": result["coverage"], "shifts": result["shifts"]}
        return plan, workbook_path.read_bytes()


def daily_grid(forecast: pd.DataFrame, coverage: pd.DataFrame, shifts: pd.DataFrame, location_id: str, day: pd.Timestamp) -> pd.DataFrame:
    """Build the same time-row/worker-slot representation shown in Excel."""
    detail = coverage[(coverage["location_id"].eq(location_id)) & (coverage["bucket_start"].dt.normalize().eq(day))]
    slots, counts = [], defaultdict(int)
    subset = shifts[(shifts["location_id"].eq(location_id)) & (shifts["shift_start"].dt.normalize().eq(day))]
    for shift in subset.sort_values(["shift_start", "role_id"]).itertuples(index=False):
        for _ in range(int(shift.headcount)):
            counts[shift.role_id] += 1
            slots.append((f"{shift.role_id} {counts[shift.role_id]}", shift.role_id, shift.shift_start, shift.shift_end))
    stats = detail.groupby("bucket_start", as_index=False).agg(
        required=("required_headcount", "sum"), scheduled=("scheduled_headcount", "sum"), shortage=("shortage_headcount", "sum")
    ).merge(forecast[["location_id", "bucket_start", "prediction"]], on="bucket_start", how="left")
    stats = stats[stats["location_id"].eq(location_id)]
    rows = []
    for item in stats.sort_values("bucket_start").itertuples(index=False):
        row = {"Time": item.bucket_start.strftime("%I:%M %p").lstrip("0")}
        for label, role, start, end in slots:
            row[label] = role if start <= item.bucket_start < end else ""
        row.update({"Required workers": item.required, "Scheduled workers": item.scheduled,
                    "Shortage": item.shortage, "Raw forecast": round(item.prediction, 1)})
        rows.append(row)
    return pd.DataFrame(rows)


def configuration_form(base: dict, revision: int, locations: list[str] | None = None) -> dict:
    """Expose the reusable planning JSON as manager-facing controls."""
    def has_role_name(value: object) -> bool:
        """Treat empty editor cells (including pandas NaN) as no role."""
        return pd.notna(value) and bool(str(value).strip())

    with st.expander("Edit hours, roles and shift rules", expanded=False):
        st.caption("These settings control the forecast calendar and the staffing optimizer. Hover over any label for its definition.")
        tab_basics, tab_hours, tab_closures, tab_roles, tab_fixed, tab_shifts, tab_locations = st.tabs(
            ["Time & paid buffers", "Opening hours", "Closures & holidays", "Roles & coverage", "Fixed windows", "Shift limits", "Locations"])
        with tab_basics:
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
        with tab_hours:
            day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            closed_weekdays = {int(day) for day in base.get("closed_weekdays", [])}
            hours = []
            for day, name in enumerate(day_names):
                opening, closing = base["operating_hours"].get(str(day), "00:00-00:00").split("-")
                hours.append({"Weekday": name, "Open": opening, "Close": closing, "Closed": day in closed_weekdays})
            hours_frame = st.data_editor(pd.DataFrame(hours), hide_index=True, disabled=["Weekday"], num_rows="fixed", key=f"hours_{revision}",
                column_config={"Open": st.column_config.TextColumn(help="First staffed time bucket on that weekday."), "Close": st.column_config.TextColumn(help="First time after staffing ends, in HH:MM."), "Closed": st.column_config.CheckboxColumn(help="Close every occurrence of this weekday.")})
            open_days = [f"{row.Weekday}: {row.Open}–{row.Close}" for row in hours_frame.itertuples(index=False) if not row.Closed]
            st.caption("Demand is covered only during these hours. Every selected shift also includes the paid before/after time above, which encourages fewer consolidated shifts without treating buffer time as demand coverage. " + " · ".join(open_days))
        with tab_closures:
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
        with tab_roles:
            st.caption("Edit these tables freely, then apply them together. The rest of the app continues using the last applied roles while you edit.")
            with st.form(f"role_rules_form_{revision}"):
                legacy_config = solver_config(base)
                roles = st.data_editor(pd.DataFrame(legacy_config.get("roles", []), columns=["role_id", "hourly_cost", "maximum_headcount"]), num_rows="dynamic", hide_index=True, key=f"roles_{revision}",
                    column_config={"role_id": st.column_config.TextColumn(help="Unique staff role name."), "hourly_cost": st.column_config.NumberColumn(help="Fully loaded hourly cost for this role."), "maximum_headcount": st.column_config.NumberColumn(help="Largest number of this role that can work at one location in the same time bucket. Leave blank for no cap.")})
                role_names = [str(row["role_id"]).strip() for row in roles.to_dict("records") if has_role_name(row.get("role_id"))]
                rule_rows = pd.DataFrame(legacy_config.get("coverage_rules", []), columns=["role_id", "type", "minimum_headcount", "demand_units_per_worker", "threshold"])
                rule_rows = rule_rows[rule_rows["role_id"].astype(str).isin(role_names)].copy()
                for role_name in role_names:
                    if role_name not in rule_rows["role_id"].astype(str).tolist():
                        rule_rows.loc[len(rule_rows)] = {"role_id": role_name, "type": "static", "minimum_headcount": 0}
                st.caption("Adding a role creates a zero-headcount rule below. Set its rule type and values before running.")
                rules = st.data_editor(rule_rows, num_rows="dynamic", hide_index=True, key=f"rules_{revision}",
                    column_config={"role_id": st.column_config.SelectboxColumn(options=role_names, help="Role affected by this rule."), "type": st.column_config.SelectboxColumn(options=["static", "ratio", "threshold"], help="Static: required every open bucket. Ratio: one worker per demand amount. Threshold: require workers only when demand reaches the value below."), "minimum_headcount": st.column_config.NumberColumn(help="Workers required for static rules, or workers added once the threshold is reached."), "demand_units_per_worker": st.column_config.NumberColumn(help="Demand amount one worker can cover for a ratio rule."), "threshold": st.column_config.NumberColumn(help="Demand amount that turns on a threshold rule. Example: threshold 30 and minimum headcount 2 means two workers when demand is 30 or more.")})
                roles_applied = st.form_submit_button("Apply role and coverage changes", type="primary")
        with tab_fixed:
            fixed_window_rows = [{key: value for key, value in window.items() if key != "eligible_roles"}
                                 for window in base.get("fixed_coverage_windows", [])]
            fixed_windows = st.data_editor(pd.DataFrame(fixed_window_rows, columns=["name", "start", "end", "minimum_headcount"]), num_rows="dynamic", hide_index=True, key=f"fixed_windows_{revision}",
                column_config={"name": st.column_config.TextColumn(help="A clear label, such as Opening or Closing."), "start": st.column_config.TextColumn(help="First covered time in HH:MM."), "end": st.column_config.TextColumn(help="First time after coverage ends, in HH:MM."), "minimum_headcount": st.column_config.NumberColumn(help="Workers required throughout this window.")})
            st.caption("An eligible role may cover this window during its normal shift; it is not counted twice.")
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
        with tab_shifts:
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
        with tab_locations:
            location_overrides = {} if locations else dict(base.get("location_overrides", {}))
            if locations:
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
            if not locations:
                st.caption("Load demand with more than one location to set location-specific hours or rules.")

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
    st.markdown('<div class="wp-brand"><div class="wp-logo">WP</div><div><b>Workforce Planning</b><span>Forecast · staff · schedule</span></div></div>', unsafe_allow_html=True)
    if "nav" not in st.session_state:
        st.session_state["nav"] = "Home"
    page = st.radio("App pages", PAGES, key="nav", label_visibility="collapsed")
    st.divider()
    status_slot = st.empty()
    st.divider()
    st.caption("Runs on your computer. Uploaded files are never saved; only setups you choose to save are written to configs/saved.")

if page == "Home":
    page_header("Workforce planning", "Plan next week's staffing",
                "Turn booking history into a forecast, then into the lowest-cost shifts that cover it.")
    tracker = st.empty()
    import_box = st.container(border=True)
    rules_box = st.container(border=True)
    plan_box = st.container(border=True)
    with import_box:
        head1 = st.empty()
        input_mode = st.radio("Data input", ["Build demand from a sales or booking export", "Upload ready demand CSV"], horizontal=True)
        uploaded = None
        sales_export = None
        if input_mode == "Upload ready demand CSV":
            uploaded = st.file_uploader("Canonical demand file", type=["csv", "xlsx"], help="Upload a CSV or .xlsx file with location_id, bucket_start, and demand_units. The first Excel worksheet is used.")
            if uploaded is None and SAMPLE_DEMAND.exists() and st.toggle(
                    "Use the included synthetic sample (16 weeks, two sites)", key="use_sample_demand",
                    help="Generated data with no real records. Turn this off to upload your own file."):
                uploaded = IncludedSample(SAMPLE_DEMAND)
        else:
            sales_export = st.file_uploader("Sales or booking export", type=["csv", "xlsx"], help="Upload a CSV or .xlsx export. The first Excel worksheet is used.")
        st.caption("Use local business time in all uploaded timestamps. The app does not convert UTC or timestamps from another time zone.")
        if sales_export is not None:
            st.caption("The first read of a new workbook can take a moment; mapping changes reuse the loaded file.")
        uploaded_locations = sorted(st.session_state.get("demand", pd.DataFrame(columns=["location_id"]))["location_id"].astype(str).unique()) if "demand" in st.session_state else []
        if uploaded is not None:
            try:
                uploaded_locations = sorted(cached_uploaded_table(uploaded.name, uploaded.getvalue(), False)["location_id"].dropna().astype(str).unique())
            except (ValueError, pd.errors.ParserError):
                pass
    with rules_box:
        head2 = st.empty()
        with st.expander("Load a saved setup"):
            saved_paths = saved_config_paths()
            saved_choice = st.selectbox("Saved local configuration", ["Choose a saved configuration"] + [path.stem for path in saved_paths])
            if saved_choice != "Choose a saved configuration" and st.button("Load selected configuration"):
                path = next(path for path in saved_paths if path.stem == saved_choice)
                st.session_state["config_seed"] = json.loads(path.read_text(encoding="utf-8"))
                st.session_state["draft_config"] = st.session_state["config_seed"]
                st.session_state["config_revision"] = st.session_state.get("config_revision", 0) + 1
                st.rerun()
            config_upload = st.file_uploader("Load saved configuration", type="json", help="Loads a prior configuration into all controls below so you can review it before running.")
            if config_upload:
                signature = (config_upload.name, len(config_upload.getvalue()))
                if signature != st.session_state.get("config_signature"):
                    try:
                        st.session_state["config_seed"] = json.loads(config_upload.getvalue().decode("utf-8"))
                        st.session_state["draft_config"] = st.session_state["config_seed"]
                        st.session_state["config_signature"] = signature
                        st.session_state["config_revision"] = st.session_state.get("config_revision", 0) + 1
                    except json.JSONDecodeError as error:
                        st.error(f"Invalid planning configuration: {error}")
                        st.stop()
        base = st.session_state.get("draft_config", st.session_state.get("config_seed", default_config()))
        revision = st.session_state.get("config_revision", 0)
        config = configuration_form(base, revision, uploaded_locations)
        st.session_state["draft_config"] = config
        summary = configuration_summary(config)
        st.markdown('<div class="wp-chips">' + "".join(f'<span class="wp-chip">{escape(part.strip())}</span>' for part in summary.replace("; ", ". ").split(". ") if part.strip()) + "</div>", unsafe_allow_html=True)
    with import_box:
        input_mapping = None
        if uploaded is not None:
            try:
                demand = validate_demand(cached_uploaded_table(uploaded.name, uploaded.getvalue(), False), int(config["bucket_minutes"]))
                input_mapping = {"mode": "canonical_demand"}
                active_config = {**config, "input_mapping": input_mapping}
                signature = (uploaded.name, len(uploaded.getvalue()))
                if signature != st.session_state.get("demand_signature"):
                    st.session_state.update({"demand_signature": signature})
                    st.session_state.pop("selection", None); st.session_state.pop("run", None)
                st.session_state["demand"], st.session_state["config"] = demand, active_config
                st.success(f"Validated {len(demand):,} demand buckets across {demand['location_id'].nunique()} location(s).")
                with st.expander("Preview uploaded demand"):
                    st.dataframe(demand.head(20), use_container_width=True, hide_index=True)
            except (ValueError, pd.errors.ParserError) as error:
                st.error(f"Demand file failed validation: {error}")

        if sales_export is not None:
            try:
                raw = cached_uploaded_table(sales_export.name, sales_export.getvalue(), True)
                if raw.empty:
                    raise ValueError("The uploaded export has no rows.")
                st.markdown("### Map your export")
                saved_mapping = config.get("input_mapping", {})
                timestamp_column = st.selectbox("Which column has the sale or appointment date and time?", raw.columns.tolist(), index=selected_index(raw.columns.tolist(), saved_mapping.get("timestamp_column") or guess_column(raw.columns, ("timestamp", "datetime", "start", "date", "time"))))
                separate_time = st.toggle("My date and time are in separate columns", value=bool(saved_mapping.get("time_column")))
                time_options = [column for column in raw.columns if column != timestamp_column]
                time_column = st.selectbox("Which column has the time?", time_options, index=selected_index(time_options, saved_mapping.get("time_column"))) if separate_time else None
                timestamp_values = raw[timestamp_column] if time_column is None else raw[timestamp_column].astype(str) + " " + raw[time_column].astype(str)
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
                saved_location = saved_mapping.get("location_column") or guess_column(raw.columns, ("location", "site", "store", "branch")) or "Use one main location"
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
                    result = build_demand(raw, timestamp_column, int(config["bucket_minutes"]), active_config,
                                          None if location_choice == "Use one main location" else location_choice,
                                          quantity_column, default_location, datetime_format, day_first, time_column)
                    if not result["issues"].empty:
                        st.error("Some sales fall outside the configured staffing calendar. Adjust operating hours or confirm the selected timestamp column, then try again.")
                        st.dataframe(result["issues"].head(25), use_container_width=True, hide_index=True)
                    else:
                        demand = validate_demand(result["demand"], int(config["bucket_minutes"]))
                        st.session_state["demand"], st.session_state["config"] = demand, active_config
                        st.session_state["demand_signature"] = (sales_export.name, len(sales_export.getvalue()), timestamp_column, location_choice, quantity_column)
                        st.session_state.pop("selection", None); st.session_state.pop("run", None)
                        st.success(f"Built {len(demand):,} demand buckets. Ignored {result['invalid_rows']:,} invalid source row(s).")
                        st.download_button("Download standardized demand CSV", demand.to_csv(index=False), "standardized_demand.csv", "text/csv")
                        with st.expander("Preview standardized demand"):
                            st.dataframe(demand.head(20), use_container_width=True, hide_index=True)
            except (ValueError, pd.errors.ParserError) as error:
                st.error(f"Could not read the sales export: {error}")

    with rules_box:
        config_to_save = {**config, "input_mapping": input_mapping} if input_mapping else config
        with st.expander("Save or share this setup"):
            st.caption("This saves your business settings and import mapping, never the uploaded data file.")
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

    with plan_box:
        head3 = st.empty()
        demand = st.session_state.get("demand")
        if demand is None:
            st.caption("Load demand in step 1 to compare forecast models and build a plan.")
        else:
            controls = st.columns(5)
            metric = controls[0].selectbox("Metric", ["wape", "mae"], format_func=str.upper)
            folds = controls[1].number_input("Backtest folds", min_value=1, max_value=12, value=2)
            training_days = controls[2].number_input("Training days", min_value=7, max_value=365, value=28)
            horizon_days = controls[3].number_input("Future days", min_value=1, max_value=56, value=7)
            confidence_label = controls[4].selectbox("Planning confidence", list(CONFIDENCE_LEVELS), help="Typical uses P50, Cautious P80, and Conservative P95 backtest residuals to set staffing demand.")
            candidates = st.multiselect("Models to compare", list(MODELS), default=["seasonal_median", "seasonal_ewma", "holt_winters", "hist_gradient_boosting"], format_func=lambda name: MODEL_SHORT.get(name, name))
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

                    predictions, scorecard = rolling_backtest_models(demand, candidates, 7, int(folds), int(training_days), show_backtest_progress)
                    progress_bar.progress(97, text="Selecting the best model")
                    st.session_state["selection"] = {"model_name": select_best_model(scorecard, metric), "metric": metric,
                        "scorecard": scorecard, "predictions": predictions, "horizon_days": int(horizon_days), "confidence_label": confidence_label}
                    st.session_state.pop("run", None)
                    progress_bar.progress(100, text="Model selection complete")
                except (ValueError, ImportError) as error:
                    progress_bar.empty()
                    st.error(f"Could not evaluate candidates: {error}")
            selection = st.session_state.get("selection")
            if selection:
                chosen_score = selection["scorecard"].loc[selection["scorecard"]["model_name"].eq(selection["model_name"]), selection["metric"]]
                score_text = (f"{float(chosen_score.iloc[0]):.1%}" if selection["metric"] == "wape" else f"{float(chosen_score.iloc[0]):.2f}") if not chosen_score.empty else ""
                st.markdown(f'<div class="wp-result"><div><b>Chosen model: {escape(model_label(selection["model_name"]))}</b><br>'
                            f'<span>Lowest {selection["metric"].upper()} on the held-out weeks ({score_text}). Compare all models on Forecast review.</span></div></div>',
                            unsafe_allow_html=True)
                if st.button("Create forecast and staffing plan", type="primary"):
                    progress_bar = st.progress(0, text="Creating the selected forecast")
                    try:
                        forecast = score_forecast(demand, config, selection["model_name"], selection["horizon_days"])
                        progress_bar.progress(20, text="Applying the selected planning confidence")
                        forecast = apply_confidence(forecast, selection["predictions"], selection["model_name"], selection["confidence_label"])
                        def show_plan_progress(percent, label):
                            progress_bar.progress(20 + int(percent * 0.8), text=label)

                        plan, workbook = make_plan(forecast, config, show_plan_progress)
                        st.session_state["run"] = {"forecast": forecast, "plan": plan, "workbook": workbook}
                        progress_bar.progress(100, text="Staffing plan complete")
                        st.success(f"Staffing plan ready: estimated labor cost ${plan['estimated_labor_cost']:,.0f}.")
                    except (ValueError, ImportError, RuntimeError) as error:
                        progress_bar.empty()
                        st.error(f"Could not create plan: {error}")
            if st.session_state.get("run"):
                st.button("Open the staffing plan  →", type="primary", on_click=go, args=("Staffing plan",), key="open_plan")

    tracker.markdown(step_tracker_html(), unsafe_allow_html=True)
    states = step_states()
    head1.markdown(section_html(1, "Import demand", "Upload a booking export or a ready demand file, or try the included sample.", states[0]), unsafe_allow_html=True)
    head2.markdown(section_html(2, "Business rules", "Opening hours, roles, coverage rules and shift limits used by the forecast and optimizer.", states[1]), unsafe_allow_html=True)
    plan_state = "done" if states[3] == "done" else ("current" if states[1] == "done" else "todo")
    head3.markdown(section_html(3, "Forecast and plan", "Compare forecast models on recent weeks they have not seen, then build the staffing plan.", plan_state), unsafe_allow_html=True)

elif page == "Staffing plan":
    run = st.session_state.get("run")
    if not run:
        page_header("Staffing plan", "Weekly staffing plan")
        empty_state("No staffing plan yet", "Import demand on Home, choose a forecast model and build the plan. It will appear here as a timeline you can review and download.", "Go to Home")
    else:
        bucket_minutes = int(st.session_state.get("config", {}).get("bucket_minutes", 30))
        forecast = run["forecast"].copy(); coverage = run["plan"]["coverage"].copy(); shifts = run["plan"]["shifts"].copy()
        for frame, columns in ((forecast, ["bucket_start"]), (coverage, ["bucket_start"]),
                               (shifts, ["shift_start", "shift_end", "coverage_start", "coverage_end"])):
            for column in columns:
                if column in frame:
                    frame[column] = pd.to_datetime(frame[column])
        required_hours = float(coverage["required_headcount"].sum()) * bucket_minutes / 60
        short_hours = float(coverage["shortage_headcount"].sum()) * bucket_minutes / 60
        paid_hours = float((shifts["paid_hours"] * shifts["headcount"]).sum()) if not shifts.empty else 0.0
        covered = 100.0 * (1 - short_hours / required_hours) if required_hours else 100.0
        chip = ('<span class="wp-chip ok">All forecast demand covered</span>' if short_hours == 0
                else f'<span class="wp-chip warn">{short_hours:,.1f} worker-hours not covered</span>')
        confidence = forecast["confidence_label"].iloc[0] if "confidence_label" in forecast else None
        model_name = forecast["model_name"].iloc[0] if "model_name" in forecast else None
        page_header("Staffing plan", "Weekly staffing plan",
                    "Role-level shifts that cover the forecast at the lowest paid cost. Review them, then assign named employees.")
        chips = chip + (f'<span class="wp-chip">Model: {escape(model_label(str(model_name)))}</span>' if model_name else "")
        chips += f'<span class="wp-chip">Planning confidence: {escape(str(confidence))}</span>' if confidence else ""
        st.markdown(f'<div class="wp-chips">{chips}</div>', unsafe_allow_html=True)
        k = st.columns(4)
        k[0].metric("Estimated labor cost", f"${run['plan']['estimated_labor_cost']:,.0f}")
        k[1].metric("Paid hours", f"{paid_hours:,.1f}", help="Includes paid time before and after each shift.")
        k[2].metric("Demand covered", f"{covered:.1f}%", help="Share of required worker-hours that scheduled shifts cover.")
        k[3].metric("Shifts", f"{int(shifts['headcount'].sum()) if not shifts.empty else 0:,}")

        weeks = sorted(forecast["bucket_start"].dt.to_period("W-SUN").unique())
        locations = sorted(forecast["location_id"].astype(str).unique())
        picks = st.columns([1.2, 1, 2.4])
        selected_week = picks[0].selectbox("Week", weeks, format_func=lambda value: f"Week of {value.start_time:%b} {value.start_time.day}, {value.start_time.year}")
        location_id = picks[1].selectbox("Location", locations) if len(locations) > 1 else locations[0]
        week_days = sorted(forecast[forecast["bucket_start"].dt.to_period("W-SUN").eq(selected_week)]["bucket_start"].dt.normalize().unique())
        with picks[2]:
            day = pd.Timestamp(pick_one("Day", week_days, lambda value: f"{pd.Timestamp(value):%a} {pd.Timestamp(value).day}", key=f"plan_day_{selected_week}"))

        day_cov = coverage[coverage["location_id"].astype(str).eq(location_id) & coverage["bucket_start"].dt.normalize().eq(day)]
        totals = (day_cov.groupby("bucket_start", as_index=False)[["required_headcount", "scheduled_headcount", "shortage_headcount"]].sum())
        left, right = st.columns([1, 1.15], gap="medium")
        with left:
            with st.container(border=True):
                card_title(f"Staff needed vs scheduled · {day:%A}")
                if totals.empty:
                    st.caption("Closed on this day.")
                else:
                    long = totals.melt(id_vars="bucket_start", value_vars=["required_headcount", "scheduled_headcount"],
                                       var_name="series", value_name="people")
                    long["series"] = long["series"].map({"required_headcount": "Needed", "scheduled_headcount": "Scheduled"})
                    long["Time"] = long["bucket_start"].map(time_label)
                    base = alt.Chart(long).encode(
                        x=alt.X("bucket_start:T", title=None, axis=alt.Axis(format="%-I %p", labelAngle=0, tickCount=8)),
                        y=alt.Y("people:Q", title="People on shift", scale=alt.Scale(zero=True), axis=alt.Axis(tickMinStep=1)),
                        color=alt.Color("series:N", scale=alt.Scale(domain=["Needed", "Scheduled"], range=["#94a3b8", TEAL])),
                        tooltip=[alt.Tooltip("Time:N"), alt.Tooltip("series:N", title="Line"), alt.Tooltip("people:Q", title="People")])
                    chart = (base.transform_filter(alt.datum.series == "Scheduled").mark_area(interpolate="step-after", opacity=.16)
                             + base.mark_line(interpolate="step-after", strokeWidth=2.4))
                    st.altair_chart(chart_theme(chart.properties(height=270)), use_container_width=True)
                    gap_slots = totals[totals["shortage_headcount"] > 0]
                    if gap_slots.empty:
                        st.caption("Every half-hour is fully staffed.")
                    else:
                        st.warning(f"{len(gap_slots)} time bucket(s) are short, starting {time_label(gap_slots['bucket_start'].min())}.")
        with right:
            with st.container(border=True):
                card_title("Shift timeline")
                day_shifts = shifts[shifts["location_id"].astype(str).eq(location_id) & shifts["shift_start"].dt.normalize().eq(day)].sort_values(["coverage_start", "role_id"]) if not shifts.empty else shifts
                if day_shifts.empty:
                    st.caption("No shifts on this day.")
                else:
                    bars, counts = [], defaultdict(int)
                    for item in day_shifts.itertuples(index=False):
                        for _ in range(int(item.headcount)):
                            counts[item.role_id] += 1
                            bars.append({"Slot": f"{str(item.role_id).capitalize()} {counts[item.role_id]}", "Role": str(item.role_id),
                                         "Paid from": item.shift_start, "Paid to": item.shift_end,
                                         "Covers from": item.coverage_start, "Covers to": item.coverage_end,
                                         "Shift": f"{time_label(item.coverage_start)} – {time_label(item.coverage_end)}",
                                         "Paid hours": float(item.paid_hours)})
                    frame = pd.DataFrame(bars)
                    order = frame["Slot"].tolist()
                    roles = sorted(frame["Role"].unique())
                    colour = alt.Color("Role:N", scale=alt.Scale(domain=roles, range=ROLE_COLOURS[:len(roles)]))
                    y = alt.Y("Slot:N", sort=order, title=None, axis=alt.Axis(labelLimit=120, labelOverlap=False, labelPadding=8))
                    tooltip = ["Slot:N", "Shift:N", alt.Tooltip("Paid hours:Q", format=".2f")]
                    paid = alt.Chart(frame).mark_bar(height=16, cornerRadius=4, opacity=.22).encode(
                        x=alt.X("Paid from:T", title=None, axis=alt.Axis(format="%-I %p", labelAngle=0, tickCount=8)), x2="Paid to:T",
                        y=y, color=colour, tooltip=tooltip)
                    cover = alt.Chart(frame).mark_bar(height=16, cornerRadius=4).encode(
                        x="Covers from:T", x2="Covers to:T", y=y, color=colour, tooltip=tooltip)
                    height = max(160, 30 * len(frame) + 50)
                    st.altair_chart(chart_theme((paid + cover).properties(height=height)), use_container_width=True)
                    st.caption("Solid bar: hours covering demand. Faded ends: paid setup and closeout time.")

        with st.container(border=True):
            card_title("Week at a glance")
            week_cov = coverage[coverage["location_id"].astype(str).eq(location_id) & coverage["bucket_start"].dt.to_period("W-SUN").eq(selected_week)]
            heat = week_cov.groupby("bucket_start", as_index=False)[["required_headcount", "shortage_headcount"]].sum()
            if heat.empty:
                st.caption("No open hours this week.")
            else:
                heat["Day"] = heat["bucket_start"].dt.strftime("%a %d")
                heat["Time"] = heat["bucket_start"].map(time_label)
                heat["minute"] = heat["bucket_start"].dt.hour * 60 + heat["bucket_start"].dt.minute
                time_order = heat.sort_values("minute")["Time"].drop_duplicates().tolist()
                day_order = heat.sort_values("bucket_start")["Day"].drop_duplicates().tolist()
                grid = alt.Chart(heat).mark_rect(cornerRadius=3, stroke="#ffffff", strokeWidth=2).encode(
                    x=alt.X("Time:N", sort=time_order, title=None, axis=alt.Axis(labelAngle=0, labelOverlap="greedy")),
                    y=alt.Y("Day:N", sort=day_order, title=None),
                    color=alt.Color("required_headcount:Q", title="People needed", scale=alt.Scale(range=["#eef6f5", TEAL, "#0b3b37"]),
                                    legend=alt.Legend(orient="right", direction="vertical", title="People", gradientLength=120)),
                    tooltip=["Day:N", "Time:N", alt.Tooltip("required_headcount:Q", title="People needed"),
                             alt.Tooltip("shortage_headcount:Q", title="Short")])
                st.altair_chart(chart_theme(grid.properties(height=34 * len(day_order) + 30)), use_container_width=True)
                st.caption("Darker cells need more people. Hover for the shortfall in any half-hour.")

        with st.expander(f"Half-hour detail for {location_id} on {day:%A, %B} {day.day}"):
            st.dataframe(daily_grid(forecast, coverage, shifts, location_id, day), use_container_width=True, hide_index=True)
        st.download_button("Download the Excel staffing schedule", run["workbook"], "staffing_schedule.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")

elif page == "Forecast review":
    selection = st.session_state.get("selection")
    if not selection:
        page_header("Forecast review", "How the forecast models compared")
        empty_state("No models compared yet", "On Home, load demand and click Evaluate and select model. Each model is tested on recent weeks it has not seen, and the results appear here.", "Go to Home")
    else:
        metric = selection["metric"]
        scorecard = selection["scorecard"].copy()
        winner = selection["model_name"]
        predictions = selection["predictions"].copy(); predictions["bucket_start"] = pd.to_datetime(predictions["bucket_start"])
        folds = int(predictions["fold"].nunique()) if "fold" in predictions else 0
        page_header("Forecast review", "How the forecast models compared",
                    f"Each model forecast the same {folds} recent week(s) without seeing them first. Lower error is better.")
        best = scorecard.loc[scorecard["model_name"].eq(winner)].iloc[0]
        bench = scorecard.loc[scorecard["model_name"].eq("seasonal_median")]
        k = st.columns(3)
        k[0].metric("Chosen model", model_label(winner))
        k[1].metric(f"Its error ({metric.upper()})", f"{best[metric]:.1%}" if metric == "wape" else f"{best[metric]:.2f}")
        if not bench.empty and winner != "seasonal_median":
            bench_value = float(bench.iloc[0][metric])
            better = 100 * (bench_value - float(best[metric])) / bench_value if bench_value else 0.0
            k[2].metric("Better than the benchmark by", f"{better:.0f}%", help="Relative reduction in error versus the same-weekday-and-time median.")
        else:
            k[2].metric("Benchmark", "Chosen model is the benchmark")
        left, right = st.columns([1, 1.2], gap="medium")
        with left:
            with st.container(border=True):
                card_title(f"Error by model ({metric.upper()})")
                board = scorecard.assign(Model=scorecard["model_name"].map(model_label),
                                         Chosen=scorecard["model_name"].eq(winner).map({True: "Chosen", False: "Other"}))
                bars = alt.Chart(board).mark_bar(cornerRadiusEnd=4, height=22).encode(
                    x=alt.X(f"{metric}:Q", title=None, axis=alt.Axis(format=".0%" if metric == "wape" else ".2f"),
                            scale=alt.Scale(domain=[0, float(board[metric].max()) * 1.22])),
                    y=alt.Y("Model:N", sort=board.sort_values(metric)["Model"].tolist(), title=None, axis=alt.Axis(labelLimit=190)),
                    color=alt.Color("Chosen:N", scale=alt.Scale(domain=["Chosen", "Other"], range=[TEAL, "#cbd5e1"]), legend=None),
                    tooltip=["Model:N", alt.Tooltip("wape:Q", title="WAPE", format=".1%"), alt.Tooltip("mae:Q", title="MAE", format=".2f"),
                             alt.Tooltip("observations:Q", title="Time buckets tested")])
                labels = bars.mark_text(align="left", dx=6, fontSize=12, fontWeight=500).encode(
                    text=alt.Text(f"{metric}:Q", format=".1%" if metric == "wape" else ".2f"), color=alt.value("#334155"))
                st.altair_chart(chart_theme((bars + labels).properties(height=60 + 34 * len(board))), use_container_width=True)
                st.caption("WAPE: total miss as a share of total demand. MAE: average miss per time bucket.")
        with right:
            with st.container(border=True):
                locations = sorted(predictions["location_id"].astype(str).unique())
                head = st.columns([1.6, 1])
                with head[0]:
                    card_title("Daily demand: forecast vs actual")
                location_id = head[1].selectbox("Location", locations, label_visibility="collapsed") if len(locations) > 1 else locations[0]
                chosen = predictions[predictions["location_id"].astype(str).eq(location_id) & predictions["model_name"].eq(winner)]
                daily = chosen.assign(day=chosen["bucket_start"].dt.normalize()).groupby("day", as_index=False)[["actual", "prediction"]].sum()
                series = daily.rename(columns={"day": "bucket_start"}).melt(id_vars="bucket_start", value_vars=["actual", "prediction"], var_name="series", value_name="demand")
                series["series"] = series["series"].map({"actual": "Actual", "prediction": "Forecast"})
                line = alt.Chart(series).mark_line(strokeWidth=2.2, point=alt.OverlayMarkDef(size=36, filled=True)).encode(
                    x=alt.X("bucket_start:T", title=None, axis=alt.Axis(format="%b %d", labelAngle=0)),
                    y=alt.Y("demand:Q", title="Demand units per day", scale=alt.Scale(zero=False)),
                    color=alt.Color("series:N", scale=alt.Scale(domain=["Actual", "Forecast"], range=["#94a3b8", TEAL]),
                                    legend=alt.Legend(orient="top", title=None)),
                    strokeDash=alt.StrokeDash("series:N", scale=alt.Scale(domain=["Actual", "Forecast"], range=[[1, 0], [5, 3]]), legend=None),
                    tooltip=[alt.Tooltip("bucket_start:T", title="Day", format="%a %b %d"), "series:N", alt.Tooltip("demand:Q", format=".1f")])
                st.altair_chart(chart_theme(line.properties(height=300)), use_container_width=True)
                st.caption("Each point is one day's total. Close lines mean the model tracked real demand well.")
        table = scorecard.assign(Model=scorecard["model_name"].map(model_label)).sort_values(metric)
        table = table[["Model", "wape", "mae", "observations"]].rename(columns={"wape": "WAPE", "mae": "MAE", "observations": "Time buckets tested"})
        st.dataframe(table, hide_index=True, use_container_width=True,
                     column_config={"WAPE": st.column_config.NumberColumn(format="percent"), "MAE": st.column_config.NumberColumn(format="%.2f")})
        with st.expander("Where the models disagreed most"):
            pivot = predictions[predictions["location_id"].astype(str).eq(location_id)].pivot_table(index=["bucket_start", "fold", "actual"], columns="model_name", values="prediction")
            pivot["Prediction spread"] = pivot.max(axis=1) - pivot.min(axis=1)
            st.caption("The 20 time buckets where candidate forecasts differed most, which are worth a manager's judgement.")
            st.dataframe(pivot.reset_index().sort_values("Prediction spread", ascending=False).head(20).round(2), use_container_width=True, hide_index=True)

elif page == "Methodology":
    page_header("Methodology", "How the planning method works",
                "The tool turns past local-time demand into a forecast, then into a role-level staffing plan. It proposes capacity; a manager still reviews it and assigns named employees.")
    with st.container(border=True):
        st.markdown("### 1. Prepare comparable demand")
        st.write("Sales or booking records are placed into equal time buckets during your operating hours. The result says how much demand occurred at each location and time, including zero-demand open periods.")
    with st.container(border=True):
        st.markdown("### 2. Compare forecasts on unseen history")
        st.write("Each candidate is trained using older days and tested on later days it did not see. The same test periods are used for every model, then the app selects the lowest score for your chosen metric.")
        st.markdown("- **MAE:** average miss per time bucket, in your demand units.\n- **WAPE:** total miss relative to total observed demand; usually the best default for comparing overall volume.")
        st.markdown("Background: [mean absolute error](https://en.wikipedia.org/wiki/Mean_absolute_error) and [weighted absolute percentage error](https://en.wikipedia.org/wiki/Mean_absolute_percentage_error).")
    with st.container(border=True):
        st.markdown("### Forecast candidates")
        model_columns = st.columns(2)
        with model_columns[0]:
            st.markdown("**Seasonal median**  ")
            st.write("Uses the typical demand at the same weekday and time. It is the transparent benchmark every other model must beat.")
            st.markdown("**Recent-weighted average (seasonal EWMA)**  ")
            st.write("Uses the same recurring pattern, but gives more weight to recent weeks when conditions are changing.")
        with model_columns[1]:
            st.markdown("**Holt-Winters**  ")
            st.write("Learns a baseline, a trend, and a repeating weekly pattern. It falls back to the benchmark when there is too little history.")
            st.markdown("[Learn about exponential smoothing](https://en.wikipedia.org/wiki/Exponential_smoothing).")
            st.markdown("**Gradient boosting**  ")
            st.write("Combines many small decision trees to learn calendar and recent-demand patterns that simple averages can miss.")
            st.markdown("[Learn about gradient boosting](https://en.wikipedia.org/wiki/Gradient_boosting) or read the [model documentation](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html).")
    with st.container(border=True):
        st.markdown("### 3. Turn demand into staffing requirements")
        st.write("Rules translate demand into role-level headcount: a constant minimum, one worker per set number of demand units, or an added minimum after a threshold. Typical, Cautious, and Conservative use increasingly protective forecast levels before those rules are applied.")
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
    page_header("Manager tutorial", "From booking export to staffing schedule",
                "Five steps, about ten minutes the first time. Saved setups make every later week faster.")
    steps = [
        ("Build demand from an export", "On Home, choose Build demand from a sales or booking export. Select its timestamp, optional location, and whether to count rows or sum a quantity column. Record timestamps in the business's local time. To explore first, choose Upload ready demand CSV and switch on the included sample."),
        ("Confirm planning rules", "Open Edit hours, roles and shift rules. Set operating hours, closures, role costs, coverage rules and permitted shift lengths, then save the setup so next week starts from it."),
        ("Compare forecast candidates", "Choose WAPE for total-volume accuracy or MAE for per-bucket accuracy, then click Evaluate and select model. Forecast review shows how each model did."),
        ("Review the staffing plan", "Use the timeline, the needed-versus-scheduled chart and the week heatmap to check coverage, gaps and cost before assigning named employees."),
        ("Export and adjust", "Download the Excel schedule for review. Adjust rules or the planning confidence and rebuild if the plan is too thin or too costly."),
    ]
    for number, (heading, body) in enumerate(steps, start=1):
        with st.container(border=True):
            st.markdown(f'<div class="wp-tutorial"><div class="wp-num current">{number}</div><div><h3 style="margin:0">{escape(heading)}</h3>'
                        f'<p>{escape(body)}</p></div></div>', unsafe_allow_html=True)
    st.button("Start planning on Home", type="primary", on_click=go, args=("Home",))

with status_slot.container():
    sidebar_status()
