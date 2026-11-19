# SOGILITY_CLIENT_DECISION_UI_V4
# SOGILITY_V8_CALENDAR_IMPACT
"""Client-facing Sogility staffing workspace, UI V2.

UI only. Reuses stage2_engine; does not modify historical files or calculations.
"""
from __future__ import annotations

import datetime as dt
from html import escape
from pathlib import Path
import sys
import math

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from practicum.stage2_engine import (
    Settings, QCOLS, read_and_validate_panel, read_membership_updates,
    read_availability, run_pipeline, excel_bytes, save_run,
)

from manager_plan_export import manager_excel_bytes, available_choices  # SOGILITY_V95_MANAGER_FINISH
from manager_finance_panel import render_membership_break_even
from manager_download_preview import render_selected_download  # STAFFING_PLANNER_V96_MINIMAL

NAV = ["Overview", "Setup & Run", "Schedule Calendar", "Booking Review", "Business Impact"]
import frontend_runtime_v202
from importlib import reload as reload_frontend_runtime
reload_frontend_runtime(frontend_runtime_v202)
frontend_runtime_v202.refresh_frontend()
from product_design_v201 import NAV_LABELS, render_help, comparison_preview, render_demand
COLOR = {"navy": "#000000", "teal": "#30BE20", "gray": "#687787", "amber": "#B77818"}

st.set_page_config(page_title="Sogility | Staffing Planner", page_icon="📅", layout="wide", initial_sidebar_state="expanded")
from brand import apply_brand
apply_brand()



def header(eyebrow: str, title: str, subtitle: str):
    st.markdown(f'<div class="sog-hero">{escape(title)}</div>',unsafe_allow_html=True)


def money(x):
    return f"${float(x):,.0f}"


def duration(dtobj):
    return pd.Timestamp(dtobj).strftime("%-I:%M %p")


def pct_coverage(df):
    req = float(df["required_trainer_hours"].sum())
    missing = float(df["uncovered_trainer_hours"].sum())
    return 100.0 * (1.0 - missing / req) if req > 0 else 100.0


def four_week_summary(weekly):
    return weekly.groupby(["scenario", "policy"], as_index=False)[
        ["required_trainer_hours", "uncovered_trainer_hours", "modeled_paid_hours", "estimated_labor_cost_usd"]
    ].sum()


def warn_block(run):
    warnings = run.get("warnings", [])
    if warnings:
        with st.expander(f"Data and modeling limitations ({len(warnings)})", expanded=False):
            for msg in warnings:
                st.warning(msg)


def style_status(run):
    if run is None:
        return '<span class="sog-pill warning">No active plan</span>'
    if (run.get('location_context') or {}).get('dataset_kind')=='synthetic':
        return '<span class="sog-pill warning">Demo data</span>'
    stale = any("DEMO-ONLY" in str(x) or "stale" in str(x).lower() for x in run["warnings"])
    if stale:
        return '<span class="sog-pill warning">Historical demo</span>'
    return '<span class="sog-pill">Draft</span>'


def selected_run_data(run):
    weekly = run["weekly"]
    settings = run["settings"]
    return weekly[(weekly["scenario"] == settings.quantile) & (weekly["policy"] == settings.policy)].copy()


def alert_if_outdated(run):
    # The sidebar displays the demo/draft status once.
    return None


def plot_cost_vs_shortage(summary):
    """Client-readable cost comparison; distinguish model shortage from staffing feasibility."""
    plot = summary.copy()
    plot["Demand target"] = plot["scenario"].str.upper()
    plot["Scheduling policy"] = plot["policy"]
    any_shortage = bool((plot["uncovered_trainer_hours"] > 1e-7).any())
    if any_shortage:
        st.warning("Some options show forecast staffing gaps.")
    try:
        import altair as alt
        chart = (alt.Chart(plot)
                 .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                 .encode(
                     x=alt.X("Demand target:N", sort=["Q80", "Q90", "Q95"], title="Demand forecast choice"),
                     xOffset=alt.XOffset("Scheduling policy:N", sort=["Cost-efficient", "Peak-ready"]),
                     y=alt.Y("estimated_labor_cost_usd:Q", title="Modeled four-week labor cost ($)", scale=alt.Scale(zero=True)),
                     color=alt.Color("Scheduling policy:N", scale=alt.Scale(domain=["Cost-efficient", "Peak-ready"], range=["#30BE20", "#000000"]), legend=alt.Legend(orient="bottom")),
                     tooltip=[alt.Tooltip("Demand target:N"), alt.Tooltip("Scheduling policy:N"), alt.Tooltip("estimated_labor_cost_usd:Q", title="Estimated cost", format="$,.0f"), alt.Tooltip("uncovered_trainer_hours:Q", title="Modeled uncovered hours", format=".1f"), alt.Tooltip("modeled_paid_hours:Q", title="Paid hours", format=".1f")],
                 ).properties(height=340))
        st.altair_chart(chart, width="stretch")
    except ImportError:
        st.bar_chart(plot.set_index("Demand target")["estimated_labor_cost_usd"])



def render_demand_heatmap(forecast, q):
    """Average modeled trainer requirements by day/time, across four weeks."""
    data = forecast.copy()
    data["block_start_dt"] = pd.to_datetime(data["block_start_dt"])
    data["Day"] = data["block_start_dt"].dt.strftime("%a")
    data["Time"] = data["block_start_dt"].dt.strftime("%H:%M")
    col = q + "_trainers"
    heat = data.groupby(["Day", "Time"], as_index=False)[col].mean()
    try:
        import altair as alt
        chart = (alt.Chart(heat).mark_rect(stroke="#FFFFFF", strokeWidth=2, cornerRadius=3)
                 .encode(
                     x=alt.X("Day:N", sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], title=None),
                     y=alt.Y("Time:N", sort=sorted(heat["Time"].unique()), title="Operating time"),
                     color=alt.Color(f"{col}:Q", title="Avg. trainers", scale=alt.Scale(range=["#F2F8F8", "#30BE20", "#000000"])),
                     tooltip=["Day:N", "Time:N", alt.Tooltip(f"{col}:Q", title="Average trainers", format=".1f")],
                 ).properties(height=280))
        st.altair_chart(chart, width="stretch")
    except ImportError:
        st.dataframe(heat.pivot(index="Time", columns="Day", values=col).round(1), width="stretch")


def render_calendar(schedule, q, policy, week, coverage):
    s = schedule[(schedule.scenario == q) & (schedule.policy == policy)].copy()
    s["week_start"] = pd.to_datetime(s["week_start"]).dt.strftime("%Y-%m-%d")
    s = s[s.week_start == week].copy()
    s["shift_start"] = pd.to_datetime(s["shift_start"])
    s["shift_end"] = pd.to_datetime(s["shift_end"])
    if s.empty:
        st.info("No shifts found for this selection.")
        return s, None
    cov = coverage[(coverage.scenario == q) & (coverage.policy == policy)].copy()
    cov["week_start"] = pd.to_datetime(cov["week_start"]).dt.strftime("%Y-%m-%d")
    cov = cov[cov.week_start == week]
    st.markdown("#### Recommended trainers by 30-minute interval")
    from headcount_component import render_headcount_day
    chosen_day=render_headcount_day(cov, f"sog_coverage_day_{q}_{policy}_{week}")
    with st.expander('Supporting evidence: anonymous weekly shift patterns'):
        start = pd.Timestamp(week)
        columns = st.columns(7, gap="small")
        for i, col in enumerate(columns):
            day = start + pd.Timedelta(days=i)
            shifts = s[s["shift_start"].dt.date == day.date()].sort_values("shift_start")
            html = '<div class="sog-day"><div class="sog-day-head">' + day.strftime("%a · %b %-d") + '</div>'
            if shifts.empty:
                html += '<div class="sog-empty">No shifts</div>'
            else:
                for r in shifts.itertuples(index=False):
                    wid = escape(str(r.worker_id))
                    times = escape(duration(r.shift_start) + "–" + duration(r.shift_end))
                    html += f'<div class="sog-shift"><strong>{wid}</strong><div>{times}</div></div>'
            html += '</div>'
            col.markdown(html, unsafe_allow_html=True)
    return s, chosen_day


def render_legacy_comparison(run):
    header("PLAN EVALUATION", "Compare staffing strategies", "Examine labor costs and shortages across demand scenarios before selecting a schedule.")
    if run is None:
        st.info("Generate a new plan in Setup & Run to compare scenarios.")
    else:
        alert_if_outdated(run)
        summary = four_week_summary(run["weekly"])
        st.markdown("#### Estimated trainer wages")
        plot_cost_vs_shortage(summary)
        display = summary.copy().rename(columns={
            "scenario": "Demand case", "policy": "Scheduling approach",
            "required_trainer_hours": "Required trainer-hours",
            "uncovered_trainer_hours": "Uncovered hours", "modeled_paid_hours": "Paid hours",
            "estimated_labor_cost_usd": "Modeled four-week cost ($)",
        })
        st.dataframe(display.round(1), hide_index=True, width="stretch")
        with st.expander("Weekly details"):
            weekly_display = run["weekly"].copy()
            numeric_cols = weekly_display.select_dtypes(include="number").columns
            weekly_display[numeric_cols] = weekly_display[numeric_cols].round(2)
            st.dataframe(weekly_display, hide_index=True, width="stretch")
        warn_block(run)

# END_LEGACY_COMPARISON

if "v2_nav" not in st.session_state:
    st.session_state["v2_nav"] = "Overview"

# Resolve legacy navigation callbacks without exposing extra primary destinations.
legacy_route=st.session_state.get('v2_nav')
if legacy_route in ('Compare Plans','Model Evidence'):
    st.session_state['v2_nav']='Overview'
    if legacy_route=='Compare Plans':st.session_state['v201_view']='Compare other staffing options'
    else:st.session_state['v201_help']=True
with st.sidebar:
    st.markdown('<div class="sog-wordmark">SOGILITY</div>',unsafe_allow_html=True)
    st.caption('Workforce Planning')
    icons=['space_dashboard','calendar_add_on','calendar_month','bar_chart','insights']
    for route,icon in zip(NAV,icons):
        st.button(NAV_LABELS[route],icon=':material/'+icon+':',key='nav_'+route,width='stretch',type='primary' if st.session_state['v2_nav']==route and not st.session_state.get('v201_help') else 'secondary',on_click=lambda dest=route:st.session_state.update(v2_nav=dest,v201_help=False))
    page=st.session_state['v2_nav']
    st.button('Help & Documentation',icon=':material/help_outline:',key='v201_help_button',type='primary' if st.session_state.get('v201_help') else 'secondary',on_click=lambda:st.session_state.update(v201_help=True),width='stretch')
    st.divider()
    active = st.session_state.get("stage2_v2_run")
    if active is not None:
        config=active['settings'];ctx=active.get('location_context') or {}
        from gm_guidance_v18 import scenario_label
        st.caption('Active plan')
        st.write(ctx.get('facility_display_name',ctx.get('location_id','Westfield')))
        st.caption(f"{pd.Timestamp(config.start):%b %d}–{pd.Timestamp(config.start)+pd.Timedelta(days=27):%b %d, %Y}")
        st.caption(scenario_label(config.quantile)+' · '+config.policy)
        st.markdown(style_status(active),unsafe_allow_html=True)
    else:
        st.caption('No active plan')
    if st.session_state.get('v201_help'):page='Model Evidence'

if page=='Overview' and st.session_state.get('stage2_v2_run') is not None:
    header('','Your staffing plan','')
    view=st.segmented_control('Overview view',['Plan summary','Compare other staffing options'],default='Plan summary',selection_mode='single',required=True,label_visibility='collapsed',key='v201_view')
    if view=='Compare other staffing options':page='Compare Plans'

run = st.session_state.get("stage2_v2_run")

if page == "Compare Plans" and run is not None:
    comparison_preview(run)

if page == "Overview":
    from visual_design_v202 import render_overview
    render_overview(run,header,show_header=run is None)

elif page == "Booking Review":
    from v20_workspace import render_data_review
    render_demand(run,header)
    with st.expander("Data readiness and validation"):
        render_data_review(lambda *args:None)

elif page == "Setup & Run":
    from setup_run_component import render_setup_run
    render_setup_run(header)
    # V10_1_SEQUENTIAL_REPLANNING
    from sequential_replanning_v101 import render as render_sequential_v101
    # Weekly GM updates are selected inside the single-file workspace.

elif page == "Compare Plans":
    with st.expander('Detailed comparison charts & tables'):
        render_legacy_comparison(run)

elif page == "Schedule Calendar":
    from visual_design_v202 import render_schedule
    render_schedule(run,header)

elif page == "Business Impact":
    from visual_design_v202 import render_business
    render_business(run,header)

else:  # Model Evidence
    header("SUPPORT", "Help & Documentation", "Guidance for planning decisions, data and technical review.")
    render_help()
    st.subheader("Technical Evidence")
    if run is None:
        st.caption("Generate a plan to view its assumptions.")
    else:
        st.caption("Forecasts use past activity. Confirm current records, staffing availability, holiday hours and pay rules before use.")
        with st.expander("Technical details and checks"):
            st.write("Demand estimates are based on historical half-hour activity; staffing is generated under the selected operating rules.")
            st.dataframe(run["quality"].astype(str), hide_index=True, width="stretch")
            config = run["settings"].__dict__
            fields = [
                ("Planning start", config.get("start")),
                ("Demand estimate", str(config.get("quantile", "")).upper()),
                ("Scheduling approach", config.get("policy")),
                ("Maximum concurrent trainers", config.get("capacity")),
                ("Minimum trainers", config.get("min_trainers")),
                ("Athletes per trainer", config.get("athletes_per_trainer")),
                ("Assumed hourly pay ($)", config.get("hourly_rate")),
                ("Minimum shift hours", config.get("min_shift_hours")),
            ]
            st.dataframe(pd.DataFrame(fields, columns=["Setting", "Value"]).astype({"Value":"string"}), hide_index=True, width="stretch")
            with st.expander("Advanced settings"):
                st.json(config)
            warn_block(run)
            st.download_button("Download technical workbook", excel_bytes(run),
                file_name="Staffing_technical_details.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# Packaged aggregate intelligence; the comparison branch above is byte-preserved.
if page == "Business Impact":
    from v20_workspace import render_commercial
    with st.expander('Membership, capacity & source evidence'):
        render_commercial()
    from v14_commercial_panels import business
    with st.expander('Explore financial scenarios'):
        business(include_reference=False)
elif page == "Model Evidence":
    from v20_workspace import _evidence_context
    context=_evidence_context()
    if context.get('location_id','westfield')=='westfield' and context.get('dataset_kind')!='synthetic':
        with st.expander('Advanced research and validation evidence'):
            from v12_evidence_panels import render_model_evidence
            render_model_evidence()
            from v14_commercial_panels import evidence
            evidence()
            from v17_evidence_panels import evidence as v17_evidence
            v17_evidence()
if page == "Model Evidence":
    from v20_workspace import render_build_info
    render_build_info()
