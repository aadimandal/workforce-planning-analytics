"""Presentation only: manager language and views over existing computed results."""
from html import escape
import pandas as pd
import streamlit as st
from gm_guidance_v18 import scenario_label
NAV_LABELS={'Overview':'Overview','Setup & Run':'Staffing Planner','Schedule Calendar':'Staffing Schedule','Booking Review':'Demand & Capacity','Business Impact':'Business Insights'}
STRATEGIES={
 'q80':('payments','Control labor costs','Less demand protection; potentially fewer paid hours.'),
 'q90':('balance','Balance cost and availability','Middle-ground protection. Provisional starting choice.'),
 'q95':('shield','Prioritize availability','Higher workload protection; potentially more paid hours.')}

def line_icon(name):
    shapes={'payments':'M3 5h18v14H3z M3 9h18 M16 14h3','balance':'M12 3v18 M4 7h16 M5 7l-3 7h6z M19 7l-3 7h6z M8 21h8','shield':'M12 2l8 4v6c0 5-8 10-8 10S4 17 4 12V6z','lock':'M6 10h12v11H6z M8 10V6a4 4 0 018 0v4','check':'M4 12l5 5L20 6','edit_calendar':'M4 5h16v15H4z M4 9h16 M8 2v6 M16 2v6 M8 15h8','event_available':'M4 5h16v15H4z M4 9h16 M12 12v6 M9 15h6'}
    return '<svg class="sog-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="'+shapes.get(name,shapes['edit_calendar'])+'"/></svg>'

def start_update(run):
    demo=(run.get('location_context') or {}).get('dataset_kind')=='synthetic'
    st.session_state.update(v2_nav='Setup & Run',v20_action='Try demo' if demo else 'Update an existing plan',v201_view='Plan summary')
    if demo:st.session_state['v20_demo_action']='Update a saved demo plan'

def strategy_guide(q='q90',policy='Cost-efficient',compact=False):
    icon,title,detail=STRATEGIES[q]
    if not compact:
        st.markdown('<div class="sog-strategy">'+line_icon(icon)+'<strong>'+escape(title)+'</strong><small>'+q.upper()+'</small></div>',unsafe_allow_html=True)
        st.caption(detail)
    with st.expander('How does staffing protection work?'):
        for code,(_,name,text) in STRATEGIES.items():st.markdown(f'**{name}** · {code.upper()}\n\n{text}')
        st.write('The model estimates a range of potential workloads. Lower protection uses a lower workload threshold; higher protection plans for a higher threshold. Actual demand can exceed any forecast.')
        st.caption('Q90 estimates the conditional 90th percentile of workload. If correctly calibrated, approximately 90% of comparable outcomes would be at or below that threshold. Historical calibration is imperfect. This does not guarantee 90% customer availability, staffing coverage, accuracy or satisfaction.')

    with st.expander('Scheduling approaches explained'):
        st.write('Protection chooses the workload to plan for. Scheduling approach chooses the permitted staffing pattern. Three protection levels × two approaches produce six alternatives when supported by the facility.')
        # Constraint illustration, rather than a fictional forecast or schedule.
        st.markdown('**Illustration of the reference rule, not a generated schedule**')
        st.markdown('<div class="sog-rule"><span>Cost-efficient<br><small>Feasible starts across opening hours</small></span><span>Peak-ready<br><small>Reference weekday 4–7 PM: no starts strictly inside window</small></span></div>',unsafe_allow_html=True)
        st.caption('The preserved reference Peak-ready rule restricts starts strictly after 4 PM and before 7 PM on weekdays. Existing feasibility rules still apply. This reference policy is not automatically approved for other facilities.')

def facility_summary(v):
    def clock(h):return pd.Timestamp('2000-01-01') .replace(hour=int(h)%24).strftime('%-I:%M %p') if h!=24 else '12:00 AM (next day)'
    st.caption(f"Weekdays {clock(v['weekday_open'])}–{clock(v['weekday_close'])} · Weekends {clock(v['weekend_open'])}–{clock(v['weekend_close'])}")
    st.caption(f"{v['min_trainers']}–{v['capacity']} trainers · up to {v['athletes_per_trainer']} athletes per trainer · ${v['hourly_rate']:g}/hour estimated cost")

def commitment_timeline(rows):
    icons=['check','lock','lock','edit_calendar','event_available']
    html='<div class="sog-timeline" role="list" aria-label="Weekly staffing commitments">'
    for row,icon in zip(rows,icons):
        label=row['Planning week'];protected='Protected' in label
        html+=f'<div class="sog-week {"protected" if protected else ""}" role="listitem"><span class="sog-line-icon" aria-hidden="true">{line_icon(icon)}</span><strong>{escape(label)}</strong><small>{escape(row["From"])}<br>through {escape(row["Through"])}</small></div>'
    st.markdown(html+'</div>',unsafe_allow_html=True)

def comparison_preview(run):
    st.subheader('Compare other staffing options')
    from manager_plan_export import available_choices,manager_excel_bytes
    rows=[];s=run['settings'];w=run['weekly'];base=w[(w.scenario==s.quantile)&(w.policy==s.policy)].estimated_labor_cost_usd.sum()
    for q,p in sorted(available_choices(run)):
        a=w[(w.scenario==q)&(w.policy==p)];c=run['coverage'];c=c[(c.scenario==q)&(c.policy==p)]
        cost=float(a.estimated_labor_cost_usd.sum())
        rows.append({'Staffing strategy':scenario_label(q),'Scheduling approach':p,'Estimated expense ($)':cost,'Difference from active draft ($)':cost-base,'Paid hours':float(a.modeled_paid_hours.sum()),'Peak trainers':int(c.scheduled_trainers.max()),'Uncovered trainer-hours':float(a.uncovered_trainer_hours.sum())})
    scope=st.radio('Compare options',['All options','Same scheduling approach','Same staffing strategy'],horizontal=True,key='v202_compare_scope')
    shown=pd.DataFrame(rows)
    if scope=='Same scheduling approach':shown=shown[shown['Scheduling approach']==s.policy]
    elif scope=='Same staffing strategy':shown=shown[shown['Staffing strategy']==scenario_label(s.quantile)]
    st.dataframe(shown.round(2),hide_index=True,width='stretch')
    pairs=sorted(available_choices(run));pair=st.selectbox('Preview an alternative',pairs,format_func=lambda x:scenario_label(x[0])+' · '+x[1],key='v201_compare_pair')
    st.caption('Preview only · active and protected staffing stay unchanged.')
    st.download_button('Download preview headcount (Excel)',manager_excel_bytes(run,*pair),file_name='Sogility_alternative_preview.xlsx',key='v201_preview_excel')

def render_demand(run,header):
    from visual_design_v202 import render_demand as render
    render(run,header)

def render_help():
    st.button('Back to Overview',icon=':material/arrow_back:',key='v201_back',on_click=lambda:st.session_state.update(v201_help=False,v2_nav='Overview',v201_view='Plan summary'))
    for title,text in [
      ('Getting started','Open Staffing Planner. Choose Create, Update or Try demo. For a new live plan, select your facility, upload one provider CSV or ZIP, confirm membership and operating rules, then generate. Demo loads sample data and dates automatically.'),
      ('Uploading data','Use one standardized operating-history CSV or supported ZIP. Include complete local open intervals, explicit zero loads and completed-month membership. Missing or duplicated intervals and incompatible facilities must be corrected. Optional analytical tables are not required for staffing.'),
      ('Operating assumptions','Westfield: two to eight concurrent trainers, up to four athletes per trainer. The ratio is a supervision ceiling; sharing separate sessions is not approved by it. Two active hours remains the configurable default. One active hour plus paid preparation/cleanup is 1.5 paid hours, distinct from one total clocked-in hour. Anonymous blocks retain a 40-hour modeled weekly safeguard; managers allocate real employees.'),
      ('Understanding financial estimates','Wages use modeled paid blocks and an illustrative rate, including 15 minutes preparation and 15 minutes cleanup per continuous block. Paid short gaps remain modeled. Availability, bookings, clock-ins, compensated hours and employer expense differ. Enter a matched baseline in Business Insights; actual savings require comparable payroll evidence.'),
      ('Weekly updates','Four-week recommendations advance seven days. The next 14 days of headcount are protected under the provisional policy; later weeks are replanned and one week appended. A future timeline is a preview, not a completed historical week. Operational revisions wait for their local effective date and completed refreshed history. Synthetic and historical replay retain explicit separation.'),
      ('Troubleshooting','Review all readiness messages, facility/timezone, planning Monday, completed membership month and cumulative history cutoff. Failed validation preserves the last plan. Closed periods differ from missing data. No support owner or hosted deployment is assigned; share the build identifier with the project owner.')]:
        with st.expander(title):st.write(text)
    with st.expander('Staffing strategies'):strategy_guide()
