"""Single-file, facility-scoped manager workspace around existing planning services."""
from dataclasses import fields
from datetime import datetime,timedelta,date
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,json,math
import pandas as pd
import streamlit as st
from practicum.stage2_engine import Settings,read_and_validate_panel
from practicum.provider_contract import Facility
from gm_guidance_v18 import scenario_label,recovery_message
ROOT=Path(__file__).resolve().parents[1]
HISTORY='Use the latest historical membership count'
MANUAL='Enter my current membership count'

def _persistent_form_key(key):
    """Persist editable form inputs, never download/button state or approval."""
    if key in ('v20_action','v20_demo_action','v20_facility_demo','v20_facility_live','v20_custom_name','v20_custom_id','v20_custom_zone'):return True
    return key.startswith('v20_') and key.endswith(('_timezone','_capacity','_min_trainers','_athletes_per_trainer','_hourly_rate','_weekday_open','_weekday_close','_weekend_open','_weekend_close','_shift','_closed','_start','_q','_policy','_basis','_members','_choice')) and '_authority_' not in key

def _restore_ui():
    saved=st.session_state.get('v20_form_values',{})
    for key,value in list(saved.items()):
        if not _persistent_form_key(key):saved.pop(key,None)
        elif key not in st.session_state:st.session_state[key]=value

def _remember_ui():
    saved=st.session_state.setdefault('v20_form_values',{})
    for key in list(st.session_state):
        if not _persistent_form_key(key):continue
        value=st.session_state[key]
        if isinstance(value,(str,int,float,bool,date)):
            saved[key]=value

def _active(run):
    st.session_state['stage2_v2_run']=run
    st.session_state['sog_draft_changed']=False

def _scope(facility_id,demo):
    key=('demo' if demo else 'live',facility_id)
    prior=st.session_state.get('v20_scope')
    if prior!=key:
        if prior and st.session_state.get('stage2_v2_run') is not None:
            st.session_state.setdefault('v20_active_runs',{})[prior]=st.session_state['stage2_v2_run']
        st.session_state['stage2_v2_run']=st.session_state.get('v20_active_runs',{}).get(key)
        st.session_state['v20_scope']=key
        st.session_state.pop('v101_result',None)
    return ('v20_demo_' if demo else 'v20_live_')+facility_id

def _error(exc):
    st.error(recovery_message(exc))
    st.caption('The last completed plan is preserved. Correct the input or ask support before retrying.')
    with st.expander('Details for technical support'):st.code(str(exc))

def _uploader(prefix,label):
    upload=st.file_uploader(label,type=['csv','zip'],key=prefix+'_file')
    if upload is not None:
        st.session_state[prefix+'_payload']=upload.getvalue()
        st.session_state[prefix+'_filename']=upload.name
    raw=st.session_state.get(prefix+'_payload')
    if raw and upload is None:st.caption('Using the file retained for this facility in this session: '+st.session_state.get(prefix+'_filename','data file'))
    return raw

def _configuration(demo):
    import v20_planning as service
    configs=service.profiles()
    ids=([x for x,v in configs.items() if v.get('synthetic') or x=='westfield'] if demo else [x for x,v in configs.items() if not v.get('synthetic')])
    options=ids+([] if demo else ['__new__'])
    st.markdown('#### 1. Select your facility')
    chosen=st.selectbox('Facility',options,format_func=lambda x:'Configure another facility' if x=='__new__' else configs[x]['label'],key='v20_facility_demo' if demo else 'v20_facility_live')
    if chosen=='__new__':
        st.info('Set up this facility using its provider code, timezone and approved operating rules. Westfield rules will not be copied.')
        label=st.text_input('Facility name',key='v20_custom_name')
        with st.expander('Provider and facility settings',expanded=True):
            code=st.text_input('Provider facility code',key='v20_custom_id',help='Use the facility code supplied with your standardized data file.')
            tz=st.text_input('Timezone',key='v20_custom_zone',placeholder='For example America/Chicago')
        cfg=dict(id=code,label=label or 'New facility',timezone=tz,settings=None,validation_status='unvalidated',approved=False,synthetic=False)
    else:cfg=dict(configs[chosen])
    prefix=_scope(cfg['id'],demo)
    return cfg,prefix

def _settings(cfg,prefix,demo):
    values=dict(cfg.get('settings') or {})
    unknown=not values
    st.markdown('#### 4. Confirm operating settings')
    if values:
        from product_design_v201 import facility_summary
        facility_summary(values)
    with st.expander('Edit facility settings',expanded=unknown):
        st.caption('Changes are planning assumptions that require management review. Other facilities need their own rules.')
        tz=st.text_input('Timezone',value=cfg.get('timezone',''),key=prefix+'_timezone',help='Filled from facility configuration. Technical support can correct this if the provider file uses another timezone.')
        cfg['timezone']=tz
        a,b=st.columns(2)
        def integer(col,label,key,low,high):
            return col.number_input(label,min_value=low,max_value=high,value=values.get(key),step=1,key=prefix+'_'+key)
        cap=integer(a,'Maximum trainers working at once','capacity',2,12)
        minimum=integer(b,'Minimum trainers while open','min_trainers',1,12)
        ratio=integer(a,'Maximum athletes per trainer','athletes_per_trainer',1,15)
        wage=b.number_input('Estimated hourly trainer cost ($)',min_value=0.,max_value=500.,value=float(values['hourly_rate']) if 'hourly_rate' in values else None,step=.5,key=prefix+'_hourly_rate',help='Modeled expense assumption; not actual payroll.')
        wo=integer(a,'Weekday opening hour','weekday_open',0,23);wc=integer(b,'Weekday closing hour','weekday_close',1,24)
        eo=integer(a,'Weekend opening hour','weekend_open',0,23);ec=integer(b,'Weekend closing hour','weekend_close',1,24)
        shift=st.selectbox('Minimum active training block (hours)',[1.,1.5,2.,3.,4.],index=[1.,1.5,2.,3.,4.].index(float(values.get('min_shift_hours',2))),key=prefix+'_shift',help='Two active hours remains the default. One active hour plus 15m prep and 15m cleanup is 1.5 paid hours; it differs from a one-hour total clock-in rule.')
        st.caption(f'{shift:g} active hours + 30 minutes paid preparation/cleanup per continuous block. Changes apply to new drafts; saved commitments retain their rules.')
        closed=st.text_area('Full-day closures — one date per line',value='\n'.join(values.get('closed_dates',())),key=prefix+'_closed',placeholder='2026-12-25')
        st.caption('Different holiday hours can be included in the optional calendar table inside your ZIP. Dates use YYYY-MM-DD.')
    approved=bool(cfg.get('approved')) or demo
    if not approved:
        approved=st.checkbox('I have confirmed this facility’s own hours, staffing and pay rules',key=prefix+'_confirmed')
        st.warning('Forecast performance for this facility is not independently validated. Current use remains a clearly labeled historical research demonstration.')
    try:today=datetime.now(ZoneInfo(cfg.get('timezone') or 'America/Indiana/Indianapolis')).date()
    except (ValueError,KeyError):today=datetime.now(ZoneInfo('America/Indiana/Indianapolis')).date()
    monday=today+timedelta(days=(7-today.weekday())%7 or 7)
    st.markdown('#### 5. Choose planning dates and staffing preference')
    start=st.date_input('Start the four-week plan on',value=pd.Timestamp('2026-11-02').date() if demo else monday,key=prefix+'_start',disabled=demo)
    from product_design_v201 import strategy_guide
    from product_design_v201 import STRATEGIES
    q=st.segmented_control('Staffing strategy',['q80','q90','q95'],default='q90',required=True,format_func=lambda code:code.upper()+' · '+STRATEGIES[code][1],key=prefix+'_q',width='stretch')
    st.caption('Q80: lower protection · Q90: provisional balanced choice · Q95: higher protection')
    allow_peak=cfg['id']=='westfield' or (demo and cfg.get('validation_status')=='synthetic_test')
    policy=st.selectbox('Scheduling approach',['Cost-efficient','Peak-ready'] if allow_peak else ['Cost-efficient'],key=prefix+'_policy')
    strategy_guide(q,policy,compact=True)
    required=[cap,minimum,ratio,wage,wo,wc,eo,ec]
    if any(x is None for x in required):return None,None,'Enter all facility operating settings before continuing.'
    if not approved:return None,None,'Confirm the facility’s own operating rules before continuing.'
    try:
        settings=Settings(start=str(start),quantile=q,policy=policy,capacity=int(cap),min_trainers=int(minimum),athletes_per_trainer=int(ratio),hourly_rate=float(wage),min_shift_hours=float(shift),weekday_open=int(wo),weekday_close=int(wc),weekend_open=int(eo),weekend_close=int(ec),closed_dates=tuple(x.strip() for x in closed.splitlines() if x.strip()),compare_all_quantiles=True,compare_policies=allow_peak,stale_data_demo_override=demo or cfg['id']!='westfield')
        settings.check();facility=Facility(cfg['id'],cfg['timezone'],cfg.get('validation_status','unvalidated'));facility.check()
        if not demo and cfg['id']!='westfield':
            if st.button('Save these facility settings',key=prefix+'_save_config'):
                from dataclasses import asdict
                import v20_planning as service
                values=asdict(settings)
                for key in ['start','quantile','policy','compare_all_quantiles','compare_policies','stale_data_demo_override']:values.pop(key,None)
                service.save_profile(dict(cfg,settings=values));st.success('Saved a separate facility configuration. Forecast validation and operational acceptance remain pending.')
        return settings,facility,None
    except (ValueError,TypeError) as exc:
        return None,None,'Check facility hours, staffing limits, timezone and planning date: '+str(exc)

def _membership(prefix,prepared,retain=None):
    choices=(["Retain the prior plan’s membership basis"] if retain is not None else [])+[HISTORY,MANUAL]
    basis=st.radio('Membership basis',choices,key=prefix+'_basis')
    info=prepared.get('effective_history') if prepared else None
    if basis.startswith('Retain'):
        old=(retain.get('location_context') or {}).get('effective_membership') or {}
        count=(retain.get('location_context') or {}).get('active_members_assumption')
        if count is not None:
            st.caption(f'Retaining the prior entered forward count: {int(count):,}. Historical growth features remain unchanged.')
            return 'retain',int(count),None
        st.caption('Retaining historical membership basis; refreshed completed-month history will be used.')
        return 'retain',None,None
    if basis==MANUAL:
        count=st.number_input('Current active membership count',min_value=1,value=None,step=1,key=prefix+'_members',help='Enter the agreed count for this facility. It affects forward planning only; historical membership and growth are preserved.')
        if count is None:return 'manual',None,'Enter your current membership count or choose completed-month history.'
        st.caption(f'Effective forward membership assumption: {int(count):,} (entered by you).')
        return 'manual',int(count),None
    if info:
        st.caption(f"Effective membership basis: {int(info['count']):,} from completed-month history ({pd.Timestamp(info['source_month']):%B %Y}).")
    else:st.caption('Upload valid operating history to see the completed-month membership count and date.')
    return 'history',None,None

def _result(run,prefix):
    from manager_plan_export import available_choices,manager_excel_bytes
    choices=sorted(available_choices(run));q,p=st.selectbox('Staffing option to review',choices,index=choices.index((run['settings'].quantile,run['settings'].policy)) if (run['settings'].quantile,run['settings'].policy) in choices else 0,format_func=lambda x:scenario_label(x[0])+' · '+x[1],key=prefix+'_download_choice')
    weekly=run['weekly'];w=weekly[(weekly.scenario==q)&(weekly.policy==p)]
    c=run['coverage'];c=c[(c.scenario==q)&(c.policy==p)]
    a,b,d=st.columns(3);a.metric('Peak recommended trainers',str(int(c.scheduled_trainers.max())));b.metric('Estimated paid hours',f'{w.modeled_paid_hours.sum():,.1f}');d.metric('Estimated four-week expense',f'${w.estimated_labor_cost_usd.sum():,.2f}')
    st.caption('Review your schedule before approval.')
    from visual_design_v202 import plan_notice
    plan_notice(run)
    st.download_button('Download headcount schedule (Excel)',manager_excel_bytes(run,q,p),file_name='Sogility_headcount_draft.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key=prefix+'_excel')
    a,b=st.columns(2)
    a.button('Review the calendar',key=prefix+'_calendar',on_click=lambda:st.session_state.update(v2_nav='Schedule Calendar'))
    b.button('Compare all calculated plans',key=prefix+'_compare',on_click=lambda:st.session_state.update(v2_nav='Compare Plans'))

def render_workspace(header):
    import v20_planning as service
    _restore_ui()
    header('STAFFING PLANNER','Create or update your staffing plan','Recommended trainer headcount every half-hour. Your manager reviews the draft and assigns employees.')
    action=st.radio('What would you like to do?',['Create a new plan','Update an existing plan','Try demo'],horizontal=True,key='v20_action')
    demo=action=='Try demo'

    if demo:st.markdown('<span class="sog-pill">Demo data · sample plan</span>',unsafe_allow_html=True)
    left,right=st.columns([1,1],gap='large') if action!='Update an existing plan' else (st.container(),st.container())
    with left:cfg,prefix=_configuration(demo)
    if action=='Update an existing plan':
        render_update(cfg,False);_remember_ui();return
    if demo:
        with left:demo_action=st.radio('Practice workflow',['Create a demo plan','Update a saved demo plan'],horizontal=True,key='v20_demo_action')
        if demo_action=='Update a saved demo plan':
            render_update(cfg,True);_remember_ui();return
    with left:
        st.markdown('#### 2. Upload your facility data')

        raw=None
        if demo:
            try:raw=service.demo_payload(cfg['id'],update=0);st.caption('Sample history · November 2, 2026 start')
            except (OSError,ValueError,KeyError) as exc:_error(exc)
        else:raw=_uploader(prefix,'Upload one operating-history CSV or supported ZIP')
        data_feedback=st.container()
        membership_slot=st.container()
    with right:settings,facility,error=_settings(cfg,prefix,demo)
    prepared=None
    if raw and settings:
        with data_feedback:
            try:
                prepared=service.prepare_upload(raw,settings,facility)
                st.caption('✓ Data validated · '+prepared['summary'][2])
                with st.expander('Loaded data details'):
                    for line in prepared['summary']:st.caption(line)
                if prepared['context'].get('dataset_kind')=='synthetic' and not demo:error='This is a synthetic practice file. Choose Try demo to use the bundled demonstration safely.'
                history,_=read_and_validate_panel(prepared['panel_bytes'])
                age=(pd.Timestamp(settings.start)-history.block_start_dt.max().normalize()).days
                if age<=0:error='Choose a planning Monday after the last historical observation.'
                elif age>14 and not settings.stale_data_demo_override:error='The operating history is more than two weeks old for this planning date. Ask the provider for a refreshed cumulative file; Try demo is available for practice.'
                if pd.Timestamp(prepared['effective_history']['source_month'])<pd.Timestamp(settings.start).to_period('M').to_timestamp()-pd.DateOffset(months=1) and not settings.stale_data_demo_override:error='The latest completed membership month is missing. Ask the provider to include updated history; a current count does not replace historical membership features.'
            except Exception as exc:error=recovery_message(exc);_error(exc)
    with membership_slot:
        st.markdown('#### 3. Confirm membership')
        basis,count,merror=_membership(prefix,prepared)
        with st.expander('Membership data quality'):
            st.caption('Historical source definitions are still under review. The conflicting August totals are not approved operational counts. The entered forward count does not replace historical monthly inputs or their growth features.')
    st.markdown('#### 6. Review readiness and generate')
    from operational_views_v22 import readiness_reasons
    reasons=readiness_reasons(error,merror,None if raw else 'Upload one valid facility CSV or ZIP to generate a plan.')
    if not prepared and not reasons:reasons=['Correct the file validation issues before generating.']
    reason=' · '.join(reasons)
    if reason:st.info(reason)
    fingerprint=hashlib.sha256((str(settings)+str(basis)+str(count)+hashlib.sha256(raw or b'').hexdigest()).encode()).hexdigest()
    previous=st.session_state.get(prefix+'_last_signature')
    if st.session_state.get('stage2_v2_run') is not None and previous and previous!=fingerprint:st.info('Settings changed. The last completed plan remains available until you generate a new draft.')
    _remember_ui()
    if st.button('Generate demo plan' if demo else 'Generate four-week plan',type='primary',disabled=bool(reason),key='v4_generate'):
        try:
            with st.status('Validating data, forecasting and checking feasible staffing…',expanded=True) as status:
                run=service.generate(settings,raw,facility,membership_basis=basis,active_members=count)
                folder=service.save_plan(run,demo=demo)
                status.update(label='Four-week headcount draft ready',state='complete',expanded=False)
            _active(run);st.session_state[prefix+'_last_signature']=fingerprint
            st.session_state[prefix+'_saved']=folder
            st.session_state[prefix+'_created']=True
            st.rerun()
        except Exception as exc:_error(exc)
    if st.session_state.get(prefix+'_created'):st.caption('✓ Proposed plan saved')
    run=st.session_state.get('stage2_v2_run')
    if run is not None:_result(run,prefix)

def render_update(config=None,demo=False):
    import v20_planning as service
    cfg=config or service.profile('westfield');prefix=_scope(cfg['id'],demo)+'_update'
    st.subheader('Update your staffing plan')
    options=service.plan_choices(cfg['id'],demo=demo)
    if not options:
        st.info('No compatible plan is saved for this facility and mode. Create a four-week plan first.');return
    try:
        if prefix+'_next_plan' in st.session_state:st.session_state[prefix+'_plan']=st.session_state.pop(prefix+'_next_plan')
        folder=st.selectbox('Choose your saved plan',options,format_func=service.friendly_plan_label,key=prefix+'_plan')
        raw_run=service.load_plan(folder,cfg['id'],demo=demo)
        if isinstance(raw_run,tuple):raw_run=raw_run[0]
        from sequential_replanning_v101 import compatible_choices,select
        pairs,issues=compatible_choices(raw_run)
        if not pairs:raise ValueError('Saved plan is incompatible; preserve it and create a reviewed new baseline.')
        pair=st.selectbox('Staffing preference',pairs,index=pairs.index((raw_run['settings'].quantile,raw_run['settings'].policy)) if (raw_run['settings'].quantile,raw_run['settings'].policy) in pairs else 0,format_func=lambda x:scenario_label(x[0])+' · '+x[1],key=prefix+'_choice')
        old=select(raw_run,*pair);settings=old['settings'];decision=pd.Timestamp(settings.start)+pd.Timedelta(days=7)
        st.caption('Next two weeks protected · provisional policy')
        from operational_views_v22 import revision_context
        chronology=revision_context(old);rows=chronology['rows']
        st.caption(f"{chronology['mode']} · Local date {chronology['local_date']} · Proposed revision {chronology['decision']}")
        from product_design_v201 import commitment_timeline
        commitment_timeline(rows)
        with st.expander('Timeline dates in a table'):st.dataframe(pd.DataFrame(rows),hide_index=True,width='stretch')
        st.caption(f"Saved rules: {settings.min_trainers}–{settings.capacity} trainers · max {settings.athletes_per_trainer} athletes/trainer · ${settings.hourly_rate:g}/hour · {settings.min_shift_hours:g}-hour active shifts. Changed committed calendars or operating rules need a reviewed new baseline.")
        st.markdown('#### Refreshed facility data')
        if demo:
            update=(decision-pd.Timestamp('2026-11-02')).days//7
            if update not in (1,2):st.info('This fixed demo includes two weekly updates. Create a fresh November 2 practice plan to repeat it.');return
            payload=service.demo_payload(cfg['id'],update=update);st.caption(f'Synthetic refreshed history through {decision:%b %d, %Y} is loaded automatically.')
        else:payload=_uploader(prefix,'Upload one refreshed operating-history CSV or supported ZIP')
        from dataclasses import replace
        ns=replace(settings,start=str(decision.date()),stale_data_demo_override=demo or cfg['id']!='westfield')
        facility=Facility(cfg['id'],(old.get('location_context') or {}).get('timezone',cfg['timezone']),(old.get('location_context') or {}).get('location_validation',cfg.get('validation_status','unvalidated')))
        prepared=service.prepare_upload(payload,ns,facility) if payload else None
        if prepared:
            for line in prepared['summary']:st.caption(line)
            if prepared['context'].get('export_cutoff'):st.caption('Refreshed export cutoff: '+str(prepared['context']['export_cutoff']))
        basis,count,error=_membership(prefix,prepared,retain=old)
        with st.expander('Review holiday exceptions'):
            st.caption('Protected dates cannot change. For editable weeks, optionally enter closures or different hours. Use local dates and half-hour times.')
            exceptions=st.data_editor(pd.DataFrame(columns=['date','closed','open','close']),num_rows='dynamic',key=prefix+'_exceptions',hide_index=True,width='stretch')
        supplied_rules=None
        if not exceptions.empty:
            from practicum.replanning_validation import exceptions_from_csv
            supplied_rules=exceptions_from_csv(exceptions.fillna('').to_csv(index=False).encode())
        token=hashlib.sha256((str(folder)+str(pair)+hashlib.sha256(payload or b'').hexdigest()+str(basis)+str(count)+str(supplied_rules)).encode()).hexdigest()
        yes=st.checkbox('I have reviewed the refreshed data, protected staffing and upcoming hours',key=prefix+'_authority_'+token[:12])
        from operational_views_v22 import readiness_reasons
        reason=' · '.join(readiness_reasons(chronology['reason'],error,None if payload else 'Upload refreshed cumulative facility history to continue.',None if yes else 'Review the plan and confirm the check above before generating an update.'))
        if reason:st.info(reason)
        _remember_ui()
        if prepared and prepared.get('availability_bytes') is not None:
            reason='Remove the optional trainer availability table for this committed headcount update, or ask support for a reviewed availability baseline. Original staffing is preserved.'
            st.info(reason)
        if st.button('Generate proposed update',type='primary',disabled=bool(reason),key='v101_run'):
            with st.status('Protecting committed staffing and recalculating later weeks…',expanded=True) as status:
                result=service.revise(old,payload,membership_basis=basis,active_members=count,approved=yes,exceptions=supplied_rules)
                status.update(label='Proposed update ready for review',state='complete',expanded=False)
            st.session_state[prefix+'_proposed']=(token,result)
        saved=st.session_state.get(prefix+'_proposed')
        if not saved or saved[0]!=token:return
        out=saved[1];m=out['metrics'];st.info('Review the protected weeks, headcount changes, paid hours and estimated expense before saving. Saving does not approve an employee roster.')
        a,b=st.columns(2);a.metric('Prior shared-week expense',f'${m["previous_cost"]:,.2f}');b.metric('Proposed shared-week expense',f'${m["revised_cost"]:,.2f}',f'${m["revised_cost"]-m["previous_cost"]:+,.2f}')
        st.caption('Shared three weeks only; newly added week excluded from this expense comparison. These are modeled differences, not savings.')
        st.dataframe(out['weekly'],hide_index=True,width='stretch');st.dataframe(out['changes'],hide_index=True,width='stretch')
        from sequential_replanning_v101 import excel
        st.download_button('Download revised headcount schedule',excel(out),file_name='Sogility_proposed_revision.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key=prefix+'_excel')
        if st.button('Save proposed plan for next week',type='primary',key='v101_save',disabled=st.session_state.get(prefix+'_saved_token')==token):
            saved_folder=service.save_revision(out,demo=demo);st.session_state[prefix+'_saved_token']=token;st.session_state[prefix+'_next_plan']=saved_folder;_active(out['run']);st.success('Saved a separate proposed revision. Original and protected staffing are preserved.');st.rerun()
    except Exception as exc:_error(exc)

def render_data_review(header):
    header('DATA READINESS','Check your planning data','Review the data used by the active staffing draft. Your provider prepares the single upload.')
    run=st.session_state.get('stage2_v2_run')
    if run is None:st.info('Create or load a staffing plan in Setup & Run to review its data. Raw database-table preparation is a technical-support task.');return
    ctx=run.get('location_context') or {};st.caption('Facility: '+str(ctx.get('location_id','unavailable'))+' · '+('Synthetic demonstration' if ctx.get('dataset_kind')=='synthetic' else 'Historical source / proposed draft'))
    st.dataframe(run['quality'].astype(str),hide_index=True,width='stretch')
    for warning in run.get('warnings',[]):st.warning(warning)

def _commercial_evidence(path=None):
    """Optional reference evidence must fail closed without invented zero metrics."""
    try:
        info=json.loads((path or Path(__file__).parent/'assets/v20/commercial_evidence.json').read_text())
        required={'capacity':('sessions','full_pct','methodology_full_pct','weekday_peak_pct','weekday_other_pct'),
                  'acquisition':('trial_records','reported_converted','record_pct'),
                  'finance':('matching_shift_records',),
                  'membership_quality':('months_differ','months_overlap','august_original','august_revised')}
        if not isinstance(info,dict) or info.get('location_id')!='westfield':return None
        for section,fields in required.items():
            if not isinstance(info.get(section),dict):return None
            for field in fields:
                value=info[section].get(field)
                if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:return None
        return info
    except (OSError,ValueError,TypeError):return None

def _evidence_context():
    context=dict((st.session_state.get('stage2_v2_run') or {}).get('location_context') or {})
    scope=st.session_state.get('v20_scope')
    if not context and scope:
        context={'location_id':scope[1],'dataset_kind':'synthetic' if scope[0]=='demo' else 'historical_actual'}
    return context

def render_commercial():
    st.subheader('Historical business intelligence')
    ctx=_evidence_context();location=ctx.get('location_id','westfield')
    if ctx.get('dataset_kind')=='synthetic':st.info('Synthetic plan results are shown above. Historical private facility evidence is not mixed into demonstration results.');return
    if location!='westfield':st.info('Historical membership, capacity and payroll intelligence is unavailable for this facility. Westfield findings are not applied here.');return
    info=_commercial_evidence()
    if info is None:st.info('Optional historical business evidence is unavailable; staffing remains fully available.');return
    st.caption('Westfield historical reference · March 2019–November 15, 2026 · refreshed November 16. These findings are not the active plan’s actuals.')
    c=info['capacity'];a,b=st.columns(2);a.metric('Reported sessions booked at capacity',f"{c['full_pct']:.2f}%");b.metric('Methodology-candidate sessions at capacity',f"{c['methodology_full_pct']:.2f}%")
    st.caption(f"{c['sessions']:,} historical session records after key/numeric checks. Methodology candidates: {c['weekday_peak_pct']:.2f}% at weekday 4–7 PM versus {c['weekday_other_pct']:.2f}% at other weekday times. Categories and reported capacity definitions remain provisional; full sessions do not establish lost bookings or trainer shortages.")
    with st.expander('Acquisition, retention and credits'):
        engagement=info.get('engagement') or {}
        checked=engagement.get('checked_in_registration_rows') if isinstance(engagement,dict) else None
        if isinstance(checked,int) and not isinstance(checked,bool) and checked>=0:
            st.metric('Historical checked-in registration records',f"{checked:,}")
            st.caption('Westfield historical registrations before September 5, 2026; not distinct visits or active subscriptions. Recent account activity does not establish churn.')
        st.caption('15,581 legacy pass records are a cumulative credit snapshot, not monthly utilization. Corrected staff linkage associates 204,189 of 207,306 selected assignments; selection does not certify actual instruction.')
        a=info['acquisition'];st.write(f"{a['reported_converted']:,} reported conversions among {a['trial_records']:,} trial-report records ({a['record_pct']:.2f}%). Repeated trials and selection limit interpretation; this is not a distinct-member conversion probability.")
        st.info('Predictive churn and conversion are unavailable: complete active eligibility, qualifying outcomes and historical observation records remain unresolved. No individual risk scores or verified churn rate are shown.')
        st.caption('Credit balances describe current or accumulated snapshots, not monthly utilization or historically known features. Low engagement is not a churn outcome.')
    with st.expander('Compensation and source quality'):
        st.write(f"{info['finance']['matching_shift_records']:,} unique shift records reconcile across overlapping source pay reports. Membership-specific compensation, employer expense and actual savings remain unverified. Do not add overlapping reports or allocate whole mixed-duty shifts.")
        quality=info['membership_quality']
        st.caption(f"{quality['months_differ']:,} of {quality['months_overlap']:,} historical monthly membership totals differ between source vintages; August reports {quality['august_original']:,} versus {quality['august_revised']:,}. Neither is established as authoritative. No consistent forecasting improvement justified replacing production history.")
    st.caption('Use these findings to review service capacity and request approved data definitions; do not infer causal retention gains, profit or maximum membership capacity.')

def render_build_info():
    with st.expander('Help and technical information'):
        names=['sogility_stage2_v2.py','v20_workspace.py','v20_planning.py','product_design_v201.py','visual_design_v202.py','chart_views_v202.py','frontend_runtime_v202.py','manager_finance_panel.py','financial_decisions_v203.py','financial_ui_v203.py','operational_views_v22.py','styles.css']
        digest=hashlib.sha256(b''.join((Path(__file__).parent/n).read_bytes() for n in names if (Path(__file__).parent/n).exists())).hexdigest()[:12]
        st.caption('Application build: V23 · '+digest)
        st.write('Create or update in Staffing Planner; review Staffing Schedule; download Excel. Provider acceptance, manager approval and hosting remain separate requirements.')
        with st.expander('Runtime details for support'):
            import sys
            st.code('Python: '+sys.executable+'\nEntry point: '+str(ROOT/'app/sogility_stage2_v2.py'))
