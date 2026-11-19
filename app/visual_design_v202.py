"""Compact manager surfaces; calculations and persistence stay in validated services."""
from html import escape
import pandas as pd
import streamlit as st
from gm_guidance_v18 import scenario_label
from chart_views_v202 import coverage_view,calendar_cells,heatmap,render_daily,render_weekly,weekly_summary,matrix_html

def context_line(run):
    s=run['settings'];ctx=run.get('location_context') or {};m=ctx.get('effective_membership') or {}
    title=ctx.get('facility_display_name',ctx.get('location_id','Westfield'))
    st.caption(f"{title} · {pd.Timestamp(s.start):%b %d}–{pd.Timestamp(s.start)+pd.Timedelta(days=27):%b %d, %Y}")
    badge='Demo data' if ctx.get('dataset_kind')=='synthetic' else 'Proposed draft'
    st.markdown('<div class="sog-context"><span class="sog-pill">'+escape(badge)+'</span><span>'+escape(scenario_label(s.quantile)+' · '+s.policy)+'</span></div>',unsafe_allow_html=True)

def plan_notice(run,q=None,policy=None):
    s=run['settings'];w=run['weekly'];w=w[(w.scenario==(q or s.quantile))&(w.policy==(policy or s.policy))];gap=float(w.uncovered_trainer_hours.sum())
    warnings=list(dict.fromkeys(str(x) for x in run.get('warnings',[])))
    actionable=[x for x in warnings if any(t in x.lower() for t in ('capacity exceeded','infeasible','missing','outside','uncovered')) and 'synthetic' not in x.lower()]
    if gap>1e-7:st.warning(f'{gap:,.1f} modeled trainer-hours uncovered. Review capacity and protected staffing.')
    elif actionable:st.warning('Planning limits need review. Open assumptions below.')
    if warnings:
        with st.expander('Assumptions & data quality'):
            for x in warnings:st.caption(x)

def render_overview(run,header,show_header=True):
    if show_header:header('','Your staffing plan','')
    if run is None:
        st.caption('Four-week trainer headcount, ready for your review.')
        st.button('Create your first plan',type='primary',icon=':material/add:',on_click=lambda:st.session_state.update(v2_nav='Setup & Run'));return
    context_line(run);s=run['settings'];w=weekly_summary(run);c=coverage_view(run)
    a,b,d,e=st.columns(4)
    a.metric('Estimated staffing wages',f'${w.estimated_labor_cost_usd.sum():,.0f}',help='Illustrative wage × validated paid hours. Excludes taxes, benefits and other employer costs.')
    b.metric('Paid trainer-hours',f'{w.modeled_paid_hours.sum():,.0f}')
    d.metric('Peak recommended trainers',f'{c.scheduled_trainers.max():.0f}')
    e.metric('Modeled uncovered hours',f'{w.uncovered_trainer_hours.sum():,.1f}'.removesuffix('.0'))
    from financial_ui_v203 import render_advantage
    render_advantage(run)
    from manager_plan_export import manager_excel_bytes
    from product_design_v201 import start_update
    a,b,d=st.columns(3)
    a.button('View schedule',icon=':material/calendar_month:',type='primary',width='stretch',on_click=lambda:st.session_state.update(v2_nav='Schedule Calendar'))
    b.download_button('Download Excel',manager_excel_bytes(run,s.quantile,s.policy),file_name='Sogility_headcount.xlsx',key='v201_overview_excel',width='stretch')
    d.button('Update plan',icon=':material/refresh:',key='v201_update',on_click=start_update,args=(run,),width='stretch')
    m=(run.get('location_context') or {}).get('effective_membership') or {}
    with st.expander('Plan details'):
        st.caption(f"Applied membership: {m.get('count','Unavailable')} · {m.get('source_month') or m.get('basis','Historical assumption')}")
        st.dataframe(w[['Week','modeled_paid_hours','estimated_labor_cost_usd','uncovered_trainer_hours']].rename(columns={'modeled_paid_hours':'Paid hours','estimated_labor_cost_usd':'Estimated wages ($)','uncovered_trainer_hours':'Uncovered hours'}),hide_index=True,width='stretch')
    plan_notice(run)

def render_demand(run,header):
    header('','Demand & Capacity','')
    if run is None:st.caption('Generate a plan to explore demand patterns.');return
    context_line(run);s=run['settings'];w=weekly_summary(run)
    from operational_views_v22 import capacity_outlook
    outlook=capacity_outlook(run)
    st.subheader('Staffing capacity outlook')
    a,b,c,d=st.columns(4)
    a.metric('Peak recommended trainers',str(outlook['peak_recommended']))
    b.metric('Concurrent trainer limit',str(outlook['trainer_limit']))
    c.metric('Staffing headroom',str(outlook['staffing_headroom']))
    d.metric('Above-limit intervals',str(outlook['above_capacity_intervals']))
    st.caption(f"Uncapped peak need: {outlook['peak_uncapped_requirement']} trainers · Above-limit duration: {outlook['above_capacity_hours']:g} hours. Staffing capacity, not studio utilization.")
    weeks=pd.to_datetime(w.week_start).tolist();week=st.selectbox('Week',weeks,format_func=lambda x:f'{x:%b %d}–{x+pd.Timedelta(days=6):%b %d}',key='v202_demand_week')
    st.subheader('When is demand highest?')
    st.altair_chart(heatmap(run,week),width='stretch',key='demand_heatmap')
    st.caption('Forecast trainer requirement · gray: closed · amber: missing')
    a,b=st.columns([1.3,1])
    with a:
        st.subheader('Daily staffing profile')
        day=st.selectbox('Date',pd.date_range(week,periods=7).date,format_func=lambda x:pd.Timestamp(x).strftime('%a, %b %d'),key='v202_demand_day')
        render_daily(run,day,'demand_profile')
    with b:
        st.subheader('Four-week paid hours');render_weekly(run,key='demand_paid_hours')
    plan_notice(run)

def render_schedule(run,header):
    header('','Staffing Schedule','')
    if run is None:st.caption('Create a plan to view recommended trainers.');return
    s=run['settings'];context_line(run)
    from manager_plan_export import available_choices,manager_excel_bytes
    pairs=sorted(available_choices(run));a,b=st.columns([1.5,1])
    pair=a.selectbox('Staffing option',pairs,index=pairs.index((s.quantile,s.policy)) if (s.quantile,s.policy) in pairs else 0,format_func=lambda x:scenario_label(x[0])+' · '+x[1],key='v202_schedule_pair')
    w=weekly_summary(run,*pair);weeks=pd.to_datetime(w.week_start).tolist();week=b.selectbox('Week',weeks,format_func=lambda x:f'{x:%b %d}–{x+pd.Timedelta(days=6):%b %d}',key='v202_schedule_week')
    # Primary output is numerical interval headcount, never worker assignments.
    st.download_button('Download headcount Excel',manager_excel_bytes(run,*pair),file_name='Sogility_headcount.xlsx',key='v202_schedule_excel',type='primary')
    audit=run.get('audit') or {}
    if audit.get('lock_end_exclusive'):
        lock=pd.Timestamp(audit['lock_end_exclusive'])
        st.caption(('Protected week' if week<lock else 'Editable future week')+' · protected through '+(lock-pd.Timedelta(days=1)).strftime('%b %d')+' · provisional policy')
    else:st.caption('Initial four-week draft · commitments apply when a weekly revision is approved for review.')
    st.markdown(matrix_html(run,week,*pair),unsafe_allow_html=True)
    plan_notice(run,*pair)
    with st.expander('Daily profile & interval details'):
        day=st.selectbox('Date',pd.date_range(week,periods=7).date,format_func=lambda x:pd.Timestamp(x).strftime('%a, %b %d'),key='v202_schedule_day')
        render_daily(run,day,'schedule_profile',*pair)
        from chart_views_v202 import daily_profile
        st.dataframe(daily_profile(run,day,*pair)[['time','status','scheduled','required']].rename(columns={'time':'Local time','status':'Calendar','scheduled':'Recommended trainers','required':'Forecast trainers'}),hide_index=True,width='stretch')
    with st.expander('Supporting work blocks'):
        x=run['schedules'];x=x[(x.scenario==pair[0])&(x.policy==pair[1])];st.dataframe(x,hide_index=True,width='stretch')
        st.caption('Internal feasibility evidence. Managers assign employees. Paid totals include preparation and cleanup.')

def render_business(run,header):
    from financial_ui_v203 import render_economics
    render_economics(run,header)
