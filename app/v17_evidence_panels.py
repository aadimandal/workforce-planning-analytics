"""Optional, aggregate-only duty and membership evidence on existing pages."""
from pathlib import Path
import json
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]

def latest():
    paths=[* (ROOT/'outputs/final_release_v17').glob('*/evidence_index.json'),* (ROOT/'outputs/v16_v17_research').glob('*/evidence_index.json')]
    for p in sorted(paths,key=lambda p:p.stat().st_mtime,reverse=True):
        try:
            data=json.loads(p.read_text())
            if data.get('version')=='V17' and data.get('status')=='ANALYTICAL_EVIDENCE_READY':return p.parent,data
        except (OSError,ValueError):continue
    return None,None

def business():
    import streamlit as st
    folder,info=latest()
    if not folder:return
    st.subheader('Performed duties and membership evidence')
    st.caption('Westfield historical reference. These findings do not establish the active plan’s actual payroll, another facility’s performance or realized savings.')
    labor=info['labor'];a,b=st.columns(2)
    a.metric('Payroll records linked to duties',f"{labor['westfield_verified_unique_export_links']:,} / {labor['westfield_payroll_rows']:,}")
    b.metric('Hours associated with Training / Coaching',f"{labor['westfield_training_related_associated_hours']:,.2f}")
    st.info('Performed-duty links partially resolve the previous role-classification gap. Generic Training or Coaching is still provisional for membership work. Mixed duties require approved time allocation; no verified membership-specific payroll or actual savings is established.')
    with st.expander('Task-linked payroll and financial limits'):
        f=pd.read_csv(folder/'labor/payroll_duty_summary.csv');f=f[f.location_id=='westfield']
        st.dataframe(f[['classification','records','source_export_paid_hours','source_export_pay_amount']],hide_index=True,width='stretch')
        st.caption('Historical source amounts at their reported rates. Unique facility/staff/date/minute shift links agree on pay and hours. Duplicate, ambiguous and unusable records are quarantined. Sessions Pay lacks session/shift/task keys and is not added to hourly wages.')
    with st.expander('Optional membership and credit intelligence'):
        c=info['credits'];st.write(info['lifecycle_verdict'])
        st.write(f"{c['westfield_credit_pass_records']:,} legacy pass records; {c['credit_pass_athletes_linking_registration_athletes']:,} link to registration athlete keys. Shared passes, missing dimension links and accumulated snapshots limit interpretation.")
        st.caption('The unused-session reports repeat the same balances. Current credit totals cannot be used as historical forecasting features. Active athlete labels do not supply an eligible subscription cohort; no individual risk or churn prediction is shown.')
    with st.expander('Updated commercial opportunities'):
        f=pd.read_csv(folder/'commercial_opportunity_register.csv')
        st.dataframe(f[['rank','issue','action','status','owner']],hide_index=True,width='stretch')

def evidence():
    import streamlit as st
    folder,info=latest()
    if not folder:return
    st.subheader('Staff relationships and operational assumptions')
    st.write('The corrected staff-array bridge reproduces 204,189 ID matches from 207,306 assignment entries. This is assignment linkage, not model confidence, actual worked time or approved trainer capacity.')
    a=info['assignments'];st.write(f"Only {100*a['concurrent_assignment_hour_share']:.3f}% of historical associated staff-hours overlap multiple sessions. Participant selections may differ from actual instructor duties.")
    with st.expander('Session and service requirement sensitivities'):
        f=pd.read_csv(folder/'demand/service_session_requirements.csv');st.dataframe(f[['origin','target_namespace','unit','required_trainer_hours','above_capacity_intervals']],hide_index=True,width='stretch')
        st.caption('Unapproved service/session rules. Dedicated-session May coverage needs nine trainers in one interval; this exceeds current capacity and is not scheduled. Requirements differ from optimized paid hours. New targets cannot silently revise legacy plans.')
    st.caption('The validated HGB, provisional Q90 and sequential MILP remain unchanged. Current credit/lifecycle snapshots do not justify historical features or churn training. A real provider sample and approved business definitions are still required.')
