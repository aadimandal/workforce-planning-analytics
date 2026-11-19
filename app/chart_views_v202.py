"""Read-only chart preparation: facility-local calendar, explicit gaps, native totals."""
from html import escape
import numpy as np
import pandas as pd
from practicum.replanning_validation import operating_slots

def local_times(values,timezone):
    t=pd.to_datetime(values,errors='raise')
    if getattr(t.dt,'tz',None) is not None:t=t.dt.tz_convert(timezone).dt.tz_localize(None)
    return t

def coverage_view(run,q=None,policy=None):
    s=run['settings'];q=q or s.quantile;policy=policy or s.policy
    c=run['coverage'].loc[lambda x:(x.scenario==q)&(x.policy==policy)].copy()
    c['block_start_dt']=local_times(c.block_start_dt,(run.get('location_context') or {}).get('timezone','America/Indiana/Indianapolis'))
    if c.block_start_dt.isna().any() or c.block_start_dt.duplicated().any():raise ValueError('Chart intervals must have unique valid local timestamps.')
    for col in ('required_trainers','scheduled_trainers'):
        c[col]=pd.to_numeric(c[col],errors='raise')
        if np.isinf(c[col]).any() or c[col].dropna().lt(0).any() or c[col].dropna().mod(1).ne(0).any():raise ValueError('Trainer counts must be finite nonnegative whole numbers or explicitly missing.')
    return c.sort_values('block_start_dt')

def calendar_cells(run,week,q=None,policy=None):
    s=run['settings'];c=coverage_view(run,q,policy);start=pd.Timestamp(week).normalize()
    slots=operating_slots(s,start=start,days=7,exceptions=run.get('calendar_exceptions'))
    # Full local day axes expose closed cells explicitly, without imputing activity.
    c=c[(c.block_start_dt>=start)&(c.block_start_dt<start+pd.Timedelta(days=7))]
    if not c.block_start_dt.isin(slots).all():raise ValueError('Chart coverage falls outside the selected facility calendar.')
    observed=c.set_index('block_start_dt');expected=set(slots);rows=[]
    for day in pd.date_range(start,periods=7):
        for minute in range(0,1440,30):
            t=day+pd.Timedelta(minutes=minute);is_open=t in expected
            row=observed.loc[t] if t in observed.index else None
            valid=row is not None and pd.notna(row.required_trainers) and pd.notna(row.scheduled_trainers)
            rows.append(dict(timestamp=t,date=str(day.date()),day=day.strftime('%a'),minute=minute,time=t.strftime('%-I:%M %p'),status='Closed' if not is_open else 'Open' if valid else 'Missing',required=float(row.required_trainers) if is_open and valid else None,scheduled=int(row.scheduled_trainers) if is_open and valid else None))
    return pd.DataFrame(rows)

def daily_profile(run,day,q=None,policy=None):
    start=pd.Timestamp(day).normalize();cells=calendar_cells(run,start-pd.Timedelta(days=start.weekday()),q,policy)
    d=cells[cells.date==str(start.date())].copy()
    d['segment']=(d.status.ne('Open')|d.status.shift().ne('Open')).cumsum()
    return d

def weekly_summary(run,q=None,policy=None):
    s=run['settings'];q=q or s.quantile;policy=policy or s.policy
    w=run['weekly'].loc[lambda x:(x.scenario==q)&(x.policy==policy)].copy().sort_values('week_start')
    w['Week']=pd.to_datetime(w.week_start).dt.strftime('%b %d')+'–'+(pd.to_datetime(w.week_start)+pd.Timedelta(days=6)).dt.strftime('%b %d')
    return w

def chart_style(chart):
    return chart.configure_view(stroke=None).configure_axis(labelColor='#50565C',titleColor='#20252A',gridColor='#EDF0F2',labelFontSize=12,titleFontSize=12).configure_legend(labelColor='#50565C',titleColor='#20252A',orient='bottom')

def heatmap(run,week,q=None,policy=None):
    import altair as alt
    cells=calendar_cells(run,week,q,policy)
    active=cells[cells.status!='Closed'].minute
    if len(active):cells=cells[cells.minute.between(max(0,int(active.min())-30),min(1410,int(active.max())+30))]
    # A nominal local-time axis avoids Vega/browser UTC conversion.
    order=cells[['minute','time']].drop_duplicates().sort_values('minute').time.tolist()
    x=alt.X('time:N',sort=order,title='Facility-local time',axis=alt.Axis(labelAngle=0,values=order[::6]))
    y=alt.Y('day:N',sort=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],title=None,axis=alt.Axis(labelOverlap=False))
    base=alt.Chart(cells).encode(x=x,y=y,tooltip=['date:N','time:N','status:N',alt.Tooltip('required:Q',title='Forecast trainers')])
    backdrop=base.mark_rect(stroke='#FFFFFF',strokeWidth=1).encode(color=alt.Color('status:N',scale=alt.Scale(domain=['Closed','Missing','Open'],range=['#EEF0F2','#F3D8B0','#FFFFFF']),legend=None))
    values=base.transform_filter(alt.datum.status=='Open').mark_rect(stroke='#FFFFFF',strokeWidth=1).encode(color=alt.Color('required:Q',title='Forecast trainers',legend=alt.Legend(orient='right',gradientLength=150),scale=alt.Scale(range=['#ECF8E9','#30BE20','#215E19'],domainMin=0)))
    return chart_style(alt.layer(backdrop,values).resolve_scale(color='independent').properties(height=210))

def profile_chart(frame,capacity):
    import altair as alt
    d=frame[frame.status=='Open'].copy();d['end_minute']=d.minute+28
    ticks=list(range(0,int(max([capacity,*d.get('required',[]),*d.get('scheduled',[])]))+1))
    hours="(floor(datum.value/60)%12 || 12) + (floor(datum.value/60)<12 ? ' AM' : ' PM')"
    x=alt.X('minute:Q',title='Local time',axis=alt.Axis(values=list(range(0,1440,120)),labelExpr=hours),scale=alt.Scale(zero=False))
    bars=alt.Chart(d).mark_bar(color='#30BE20',opacity=.8,orient='vertical').encode(x=x,x2='end_minute:Q',y=alt.Y('scheduled:Q',title='Trainers',scale=alt.Scale(domain=[0,max(ticks)],zero=True),axis=alt.Axis(values=ticks)),y2=alt.Y2(datum=0),tooltip=['date:N','time:N',alt.Tooltip('scheduled:Q',title='Recommended trainers')])
    # Extend each step only to its final open half-hour's end. Segments never
    # connect across missing or closed intervals.
    ends=d.groupby('segment',as_index=False).tail(1).copy();ends['minute']+=30
    steps=pd.concat([d,ends],ignore_index=True).sort_values(['segment','minute'])
    line=alt.Chart(steps).mark_line(color='#111820',interpolate='step-after',strokeWidth=2).encode(x=x,y=alt.Y('required:Q',scale=alt.Scale(domain=[0,max(ticks)],zero=True)),detail='segment:N',tooltip=['time:N',alt.Tooltip('required:Q',title='Forecast trainers')])
    limit=alt.Chart(pd.DataFrame({'limit':[capacity]})).mark_rule(color='#707B85',strokeDash=[5,4]).encode(y='limit:Q',tooltip=[alt.Tooltip('limit:Q',title='Trainer limit')])
    return chart_style(alt.layer(bars,line,limit).properties(height=230))

def render_daily(run,day,key,q=None,policy=None):
    import streamlit as st
    d=daily_profile(run,day,q,policy)
    if d.status.eq('Missing').any():st.warning('Missing operating intervals. Gaps are not zero demand.')
    if not d.status.eq('Open').any():st.caption('Closed' if d.status.eq('Closed').all() else 'No valid intervals');return
    st.altair_chart(profile_chart(d,run['settings'].capacity),width='stretch',key=key)
    st.caption('Green bars: recommended trainers · Black steps: forecast need · Dashed: trainer limit')

def weekly_chart(run,q=None,policy=None):
    import altair as alt
    w=weekly_summary(run,q,policy)
    base=alt.Chart(w).encode(x=alt.X('Week:N',sort=w.Week.tolist(),title=None,axis=alt.Axis(labelAngle=0)),y=alt.Y('modeled_paid_hours:Q',title='Paid trainer-hours',scale=alt.Scale(zero=True)),tooltip=['Week:N',alt.Tooltip('modeled_paid_hours:Q',title='Paid hours',format=',.1f'),alt.Tooltip('estimated_labor_cost_usd:Q',title='Estimated wages',format='$,.0f')])
    bars=base.mark_bar(color='#30BE20',size=34,cornerRadiusTopLeft=3,cornerRadiusTopRight=3)
    labels=base.mark_text(dy=-9,color='#20252A',fontSize=12).encode(text=alt.Text('modeled_paid_hours:Q',format=',.1f'))
    return chart_style(alt.layer(bars,labels).properties(height=230))

def render_weekly(run,q=None,policy=None,key='weekly'):
    import altair as alt
    import streamlit as st
    st.altair_chart(weekly_chart(run,q,policy),width='stretch',key=key)

def matrix_html(run,week,q=None,policy=None):
    c=calendar_cells(run,week,q,policy);opened=c[c.status!='Closed'];minutes=sorted(opened.minute.unique())
    if not minutes:return '<p>Closed this week</p>'
    # Keep contextual closed periods between earliest/latest open slots.
    c=c[(c.minute>=min(minutes))&(c.minute<=max(minutes))]
    days=c[['date','day']].drop_duplicates();out='<div class="sog-matrix-scroll"><table class="sog-matrix"><caption>Recommended trainers · 30-minute intervals</caption><thead><tr><th scope="col">Local time</th>'
    for row in days.itertuples():out+='<th scope="col">'+escape(row.day)+'<small>'+pd.Timestamp(row.date).strftime('%b %d')+'</small></th>'
    out+='</tr></thead><tbody>'
    for minute in sorted(c.minute.unique()):
        group=c[c.minute==minute];out+='<tr><th scope="row">'+escape(group.time.iloc[0])+'</th>'
        for row in group.itertuples():
            value=str(int(row.scheduled)) if row.status=='Open' else 'Closed' if row.status=='Closed' else 'Missing'
            alpha=.06+.22*row.scheduled/max(1,run['settings'].capacity) if row.status=='Open' else 0
            shortage=row.status=='Open' and row.required>row.scheduled
            title=f'{row.date} {row.time} · {value}'+(f' · Forecast needs {int(row.required)}' if shortage else '')
            shown=value+'<small>Gap '+str(int(row.required-row.scheduled))+'</small>' if shortage else value
            out+=f'<td class="{row.status.lower()}{" shortage" if shortage else ""}" title="{escape(title)}" style="background:rgba(48,190,32,{alpha:.3f})">{shown}</td>'
        out+='</tr>'
    return out+'</tbody></table></div>'
