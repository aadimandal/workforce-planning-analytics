"""Concise financial views; no saved-plan writes or implicit historical baselines."""
from html import escape
import hashlib
import pandas as pd
import streamlit as st
from financial_decisions_v203 import plan_totals,alternative_comparison,ComparableBaseline,baseline_comparison,growth_inputs,evaluate_membership


def plan_namespace(run):
    s=run['settings'];ctx=run.get('location_context') or {}
    return 'v203_'+hashlib.sha256(repr((ctx.get('location_id','westfield'),ctx.get('dataset_kind'),str(s),run.get('calendar_exceptions'))).encode()).hexdigest()[:12]


def render_advantage(run):
    try:result=alternative_comparison(run)
    except ValueError as exc:st.caption('Financial comparison unavailable: '+str(exc));return
    if result is None:st.caption('Policy comparison unavailable for this saved revision; it retains the selected alternative.');return
    a=result['selected'];b=result['baseline'];amount=result['wage_difference'];hours=result['paid_hour_difference'];risk=result['uncovered_hour_change']
    st.subheader('Financial advantage' if result['financial_advantage'] else 'Financial trade-off')
    st.caption(f"Selected {a['policy']} · Compared with {b['policy']} · Same {a['scenario'].upper()} workload")
    pct=result['expense_difference_pct']
    figures=[(f'${abs(amount):,.0f}','Lower estimated wages' if amount>=0 else 'Higher estimated wages'),(f'{abs(hours):,.1f}'.removesuffix('.0')+'h','Fewer paid hours' if hours>=0 else 'Additional paid hours'),('Unavailable' if pct is None else f'{abs(pct):.1f}%','Lower estimated expense' if amount>=0 else 'Higher estimated expense')]
    html='<div class="sog-advantage-grid">'+''.join('<div><strong>'+escape(value)+'</strong><small>'+escape(label)+'</small></div>' for value,label in figures)+'</div>'
    st.markdown(html,unsafe_allow_html=True)
    change=f'{risk:+,.1f}' if abs(risk)>1e-6 else '0'
    st.caption(f"Versus {b['policy']} at the same demand protection: {change} modeled uncovered-hour change. Estimated difference, not actual payroll savings.")
    if risk>1e-6:st.warning('Lower expense does not imply a better plan: the selected option has more modeled uncovered hours.')


def expense_chart_html(result):
    a=result['selected'];b=result['baseline'];rows=sorted([a,b],key=lambda x:0 if x['policy']=='Cost-efficient' else 1);maximum=max(1.,*[x['wages'] for x in rows])
    html='<section class="sog-expense-comparison" aria-label="Staffing expense comparison from zero baseline">'
    for row in rows:
        color='#30BE20' if row['policy']==a['policy'] else '#A7B2BE';width=100*row['wages']/maximum
        html+=f'<div class="sog-expense-label"><strong>{escape(row["policy"])}</strong><strong>${row["wages"]:,.0f}</strong></div><div class="sog-expense-track"><div role="img" aria-label="{escape(row["policy"])}: estimated wages ${row["wages"]:,.2f}" style="width:{width:.6f}%;background:{color}"></div></div>'
    html+='<table><thead><tr><th scope="col">Metric</th>'+''.join('<th scope="col">'+escape(x['policy'])+'</th>' for x in rows)+'</tr></thead><tbody>'
    for label,key,fmt in [('Paid hours','paid_hours',',.1f'),('Uncovered hours','uncovered_hours',',.1f'),('Estimated wages','wages',',.0f'),('Late weekday active-block starts','late_starts',',.0f')]:
        if key=='late_starts' and any(x.get(key) is None for x in rows):continue
        html+='<tr><th scope="row">'+label+'</th>'+''.join('<td>'+('$' if key=='wages' else '')+format(x[key],fmt).removesuffix('.0')+'</td>' for x in rows)+'</tr>'
    return html+'</tbody></table></section>'


def render_policy_comparison(run):
    result=alternative_comparison(run)
    st.subheader('Staffing expense comparison')
    if result is None:st.caption('Only the selected policy is stored in this plan. Open its original six-option plan to compare approaches.');return
    from operational_views_v22 import policy_timing
    for item in (result['selected'],result['baseline']):
        timing=policy_timing(run,item['scenario'],item['policy'])
        item['late_starts']=timing['late_weekday_active_block_starts'] if timing else None
    st.markdown(expense_chart_html(result),unsafe_allow_html=True)
    a=result['selected'];b=result['baseline'];amount=result['wage_difference'];risk=result['uncovered_hour_change']
    if abs(risk)<1e-6:
        cheaper=a['policy'] if amount>=0 else b['policy']
        st.caption(f'{cheaper} has ${abs(amount):,.0f} lower estimated wages with the same modeled uncovered hours.')
    else:st.caption(f"Selected {a['policy']}: ${amount:+,.0f} estimated wage reduction; {risk:+,.1f} modeled uncovered-hour change versus {b['policy']}.")
    if a.get('late_starts') is not None and b.get('late_starts') is not None:
        expense_change=('+' if -amount>=0 else '−')+f'${abs(amount):,.0f}'
        st.caption(f"Selected versus {b['policy']}: {expense_change} estimated expense · {a['late_starts']-b['late_starts']:+d} late weekday active-block starts · {risk:+,.1f} modeled uncovered hours.")
    if risk>1e-6:st.warning('The selected option has more modeled uncovered hours. Review the trade-off before approval.')
    with st.expander('Comparison assumptions & capacity'):
        st.caption('Same facility, dates, workload threshold, wage basis and calendar. Equal modeled gaps do not establish equal actual customer availability.')
        st.caption('Late starts count native active-pattern rows beginning strictly after 4 PM and before 7 PM on weekdays. Several active patterns may share one paid block. Fewer late starts do not guarantee better service.')
        st.write(f"Uncapped forecast requirement: {a['uncapped_required_hours']:,.1f} trainer-hours. Capacity-limited workload: {a['capacity_limited_hours']:,.1f} trainer-hours. Gaps use uncapped requirements even though the solver targets physical capacity.")


def render_baseline(run):
    st.subheader('Potential labor expense reduction')
    with st.expander('Enter a comparable four-week baseline',expanded=True):
        s=run['settings'];ctx=run.get('location_context') or {};plan=plan_totals(run);prefix=plan_namespace(run)
        st.caption('Manager-entered hypothetical comparison · authoritative membership-duty payroll baseline unavailable.')
        a,b=st.columns(2);start=a.date_input('Baseline period starts',value=pd.Timestamp(s.start).date(),key=prefix+'_baseline_start');end=b.date_input('Baseline period ends',value=(pd.Timestamp(s.start)+pd.Timedelta(days=27)).date(),key=prefix+'_baseline_end')
        mode=st.radio('Baseline quantity',['Paid trainer-hours','Wage expense'],horizontal=True,key=prefix+'_baseline_mode')
        a,b=st.columns(2);quantity=a.number_input('Comparable paid hours' if mode=='Paid trainer-hours' else 'Comparable wage expense ($)',min_value=0.,value=None,key=prefix+'_baseline_hours' if mode=='Paid trainer-hours' else prefix+'_baseline_expense')
        wage=b.number_input('Baseline hourly wage ($)',min_value=.01,value=None,key=prefix+'_baseline_wage',help=f"Use the plan wage basis (${s.hourly_rate:g}/hour) for a staffing-efficiency comparison; exclude employer overhead.")
        confirmed=st.checkbox('I confirm the same facility, membership-training duties, calendar, wage basis and paid preparation/cleanup',key=prefix+'_baseline_confirm')
        if quantity is None or wage is None:st.caption('Enter the baseline and wage, then confirm its scope.');return
        try:
            baseline=ComparableBaseline(plan['facility'],str(start),str(end),wage,confirmed,paid_hours=quantity if mode=='Paid trainer-hours' else None,wage_expense=quantity if mode=='Wage expense' else None)
            result=baseline_comparison(run,baseline)
        except ValueError as exc:st.caption(str(exc));return
        delta=result['expense_difference'];a,b,c=st.columns(3);a.metric('Potential estimated expense reduction' if delta>=0 else 'Estimated expense increase',f'${abs(delta):,.0f}');b.metric('Paid-hour difference','Unavailable' if result['paid_hour_difference'] is None else f"{result['paid_hour_difference']:+,.1f}");c.metric('Expense difference','Unavailable' if result['expense_difference_pct'] is None else f"{result['expense_difference_pct']:+.1f}%")
        st.caption('Explicit assumptions only. Baseline service quality is unverified; the selected plan’s modeled gap remains '+f"{plan['uncovered_hours']:,.1f} hours.")


def _growth_source(run):
    import v20_planning as service
    ctx=run.get('location_context') or {};fid=ctx.get('location_id','westfield');demo=ctx.get('dataset_kind')=='synthetic'
    if demo:
        index=(pd.Timestamp(run['settings'].start)-pd.Timestamp('2026-11-02')).days//7
        try:return service.demo_payload(fid,index) if index in (0,1,2) else None
        except (ValueError,OSError):return None
    return st.session_state.get('v20_live_'+fid+'_payload')


def render_growth(run):
    with st.expander('Explore membership assumptions'):
        st.caption('Conditional workload scenario · unchanged HGB/MILP · never replaces the active plan or committed staffing.')
        raw=_growth_source(run);prefix=plan_namespace(run)
        if raw is None:st.caption('Original facility input is unavailable in this session. Open Staffing Planner to explore an explicitly entered count.');return
        try:facility,low,high=growth_inputs(run,raw)
        except ValueError as exc:st.caption(str(exc));return
        st.caption(f'Observed training-feature support: {low:,.0f}–{high:,.0f} members. Outside-range extrapolation is disabled; results are not a validated growth forecast.')
        count=st.number_input('Conditional active membership',min_value=1,value=None,step=1,key=prefix+'_growth_members')
        valid=count is not None and low<=count<=high
        if not valid:st.caption('Enter a whole-number count within the displayed historical range.')
        token=hashlib.sha256((str(run['settings'])+str(run.get('location_context'))+str(run.get('calendar_exceptions'))+hashlib.sha256(raw).hexdigest()+str(count)).encode()).hexdigest()
        if st.button('Evaluate conditional scenario',disabled=not valid,key=prefix+'_growth_run'):
            try:
                with st.spinner('Forecasting and optimizing this conditional scenario…'):
                    result=evaluate_membership(run,raw,count)
                st.session_state['v203_growth_result']=(token,result)
            except Exception as exc:
                st.session_state.pop('v203_growth_result',None)
                from v20_workspace import _error
                _error(exc)
                return
        saved=st.session_state.get('v203_growth_result')
        if not saved or saved[0]!=token:return
        candidate=saved[1];base=plan_totals(run);future=plan_totals(candidate)
        rows=[]
        for label,key in [('Forecast trainer-hours','uncapped_required_hours'),('Paid trainer-hours','paid_hours'),('Estimated wages ($)','wages'),('Peak trainers','peak'),('Modeled uncovered hours','uncovered_hours'),('Above-capacity trainer-hours','capacity_limited_hours')]:rows.append({'Metric':label,'Active plan':base[key],'Conditional scenario':future[key]})
        st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        if future['capacity_limited_hours']>0:st.warning('Conditional demand exceeds facility capacity. This scenario does not establish a safe membership ceiling.')
        st.caption('Historical membership series/growth features preserved. HGB response may be flat; no linear staffing, retention or revenue uplift is assumed.')


def render_economics(run,header):
    from visual_design_v202 import context_line
    header('','Business Insights','')
    if run is None:st.caption('Generate a plan to review staffing economics.');return
    context_line(run);plan=plan_totals(run);a,b,c=st.columns(3)
    a.metric('Estimated wages',f"${plan['wages']:,.0f}");b.metric('Paid trainer-hours',f"{plan['paid_hours']:,.0f}");c.metric('Modeled uncovered hours',f"{plan['uncovered_hours']:,.1f}".removesuffix('.0'))
    st.caption(f"Assumed wage ${plan['hourly_wage']:g}/hour · excludes employer overhead")
    if plan['capacity_limited_hours']>1e-6:st.warning(f"Forecast workload exceeds physical capacity by {plan['capacity_limited_hours']:,.1f} trainer-hours; this is included in the reported gap.")
    render_policy_comparison(run);render_baseline(run)
    st.subheader('Membership growth & financial scenarios');render_growth(run)
    result=alternative_comparison(run)
    if result is not None and abs(result['wage_difference'])>1e-6:
        with st.expander('Contribution required for additional staffing'):
            st.caption(f"Additional estimated wages to offset: ${abs(result['wage_difference']):,.0f}")
            from manager_finance_panel import render_membership_break_even
            render_membership_break_even(None,abs(result['wage_difference']))
