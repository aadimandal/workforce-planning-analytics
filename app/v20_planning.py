"""Manager workflow adapters around the unchanged forecasting and MILP engines.

One package in, explicit effective membership out. No global mutable upload cache.
"""
from __future__ import annotations
from dataclasses import asdict,replace
from datetime import datetime,timezone
from io import BytesIO
from pathlib import Path,PurePosixPath
import hashlib,json,re,shutil,uuid,zipfile
import numpy as np
import pandas as pd
from practicum.stage2_engine import Settings,MEM_COLS,read_and_validate_panel,read_membership_updates,read_availability
from practicum.provider_contract import Facility
from practicum.commercial_package import accept_source,VERSION
from practicum.replanning_validation import normalize_exceptions,exceptions_from_csv,knowledge_snapshot,history_digest

ROOT=Path(__file__).resolve().parents[1]
ASSETS=Path(__file__).with_name('assets')/'v20'
EXTRA_FILES={'monthly_membership.csv','trainer_availability.csv','calendar_exceptions.csv'}

def _key(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}',value):raise ValueError('Use a facility identifier containing lowercase letters, numbers, hyphens or underscores.')
    return value

def profiles(root=ROOT):
    data=json.loads((ASSETS/'facilities.json').read_text());items={x['id']:x for x in data}
    base=Path(root)/'outputs/v20_facility_configs'
    if base.is_dir():
        for folder in base.iterdir():
            if not folder.is_dir() or folder.is_symlink():continue
            for p in sorted(folder.glob('*.json'),reverse=True):
                try:
                    x=json.loads(p.read_text());_key(x['id']);Facility(x['id'],x['timezone']).check()
                    if not x.get('synthetic') and x['id']!='westfield':items[x['id']]=x
                    break
                except (OSError,ValueError,KeyError):continue
    return items

def profile(facility_id,root=ROOT):
    try:return profiles(root)[facility_id]
    except KeyError:raise ValueError('Choose a configured facility or save its own settings.') from None

def save_profile(config,root=ROOT):
    x=dict(config);_key(x['id']);Facility(x['id'],x['timezone']).check()
    if x['id'] in ('westfield','demo_lakeside'):raise ValueError('Westfield reference settings cannot be overwritten here; save a scenario or use its current rules.')
    Settings(start='2026-11-02',**x['settings']).check()
    x.update(synthetic=False,approved=False,validation_status='manager_configured',configuration_status='Manager-confirmed rules; forecasting acceptance pending')
    folder=Path(root)/'outputs/v20_facility_configs'/x['id'];folder.mkdir(parents=True,exist_ok=True)
    p=folder/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+uuid.uuid4().hex[:8]+'.json');p.write_text(json.dumps(x,indent=2));return p

def demo_payload(facility_id,update=0):
    if facility_id not in ('westfield','demo_lakeside') or update not in (0,1,2):raise ValueError('Choose a bundled demonstration and one of its two weekly updates.')
    name=['initial.csv','update_1.csv','update_2.csv'][update]
    return (ASSETS/facility_id/name).read_bytes()

def _zip_parts(raw):
    if not raw or not raw.startswith(b'PK'):return raw,{},None
    if len(raw)>40_000_000:raise ValueError('Package exceeds 40 MB compressed.')
    try:z=zipfile.ZipFile(BytesIO(raw))
    except zipfile.BadZipFile:raise ValueError('Invalid ZIP package.') from None
    info=z.infolist();names=[i.filename for i in info]
    if len(names)!=len(set(names)) or any(PurePosixPath(n).name!=n for n in names):raise ValueError('Use unique flat ZIP filenames without directories.')
    if sum(i.file_size for i in info)>80_000_000 or any(i.file_size>40_000_000 or i.flag_bits&1 or (i.external_attr>>16)&0o170000==0o120000 for i in info):raise ValueError('Unsupported package size, encryption or linked file.')
    extras={n:z.read(n) for n in EXTRA_FILES if n in names}
    core={n:z.read(n) for n in names if n not in EXTRA_FILES}
    # The established reader validates manifest, strict allowed names and optional analytics.
    buf=BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as clean:
        for name,value in core.items():clean.writestr(name,value)
    return buf.getvalue(),extras,core

def _replace_history(core_raw,core_files,table):
    if core_files is None:return table
    core_files=dict(core_files);core_files['operating_history.csv']=table;buf=BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for n,b in core_files.items():z.writestr(n,b)
    return buf.getvalue()

def _merge_history(raw_history,updates,settings,facility,context):
    fields=set(pd.read_csv(BytesIO(updates),nrows=0).columns)
    if fields-set(['month',*MEM_COLS]):raise ValueError('Optional monthly membership accepts only month and aggregate membership state fields.')
    m=read_membership_updates(updates)
    if m is None:return raw_history
    if len(m)==0:raise ValueError('The optional monthly membership table is empty.')
    if not np.isfinite(m.active_members).all() or m.active_members.mod(1).ne(0).any():raise ValueError('Monthly membership counts must be finite whole numbers.')
    origin=pd.Timestamp(settings.start).to_period('M').to_timestamp()
    cutoff=pd.Timestamp(context['export_cutoff']).tz_convert(facility.timezone).tz_localize(None).to_period('M').to_timestamp() if context.get('export_cutoff') else origin
    if m.month.ge(min(origin,cutoff)).any():raise ValueError('Optional monthly membership must contain completed months known before both export and planning origin.')
    src=pd.read_csv(BytesIO(raw_history));stamp=pd.to_datetime(src.block_start_dt,utc=True).dt.tz_convert(facility.timezone).dt.tz_localize(None) if 'location_id' in src else pd.to_datetime(src.block_start_dt)
    months=stamp.dt.to_period('M').dt.to_timestamp();state=src[MEM_COLS].copy();state['month']=months
    state=state.groupby('month',as_index=True).last().apply(pd.to_numeric,errors='coerce')
    if not m.month.isin(state.index).all():raise ValueError('Optional monthly counts require the same months of operating history in the single file.')
    combined=state.copy()
    for row in m.itertuples(index=False):combined.loc[row.month,'active_members']=row.active_members
    for n in (1,3,6):
        col=f'membership_change_{n}m'
        for month in combined.index:
            previous=month-pd.DateOffset(months=n)
            if previous in combined.index:
                a,b=combined.loc[month,'active_members'],combined.loc[previous,'active_members']
                combined.loc[month,col]=a/b-1 if pd.notna(a) and pd.notna(b) and b else np.nan
        supplied=m[m[col].notna()]
        for row in supplied.itertuples(index=False):
            expected=combined.loc[row.month,col]
            if pd.isna(expected) or not np.isclose(getattr(row,col),expected):raise ValueError('Optional membership growth does not match exact calendar-month counts.')
    for col in MEM_COLS:src[col]=months.map(combined[col]).to_numpy()
    return src.to_csv(index=False).encode()

def prepare_upload(raw,settings,facility):
    if not raw:raise ValueError('Upload one operating-history CSV or supported ZIP, or choose Try a demo.')
    core_raw,extras,core_files=_zip_parts(raw)
    prepared=accept_source(core_raw,settings,facility)
    if facility.location_id!='westfield' and prepared['context'].get('input_kind')=='legacy_prepared':raise ValueError('Other facilities require a facility-identified provider CSV; unscoped legacy history cannot be assigned to a different facility.')
    if 'monthly_membership.csv' in extras:
        operating=core_files['operating_history.csv']
        operating=_merge_history(operating,extras['monthly_membership.csv'],settings,facility,prepared['context'])
        core_raw=_replace_history(core_raw,core_files,operating);prepared=accept_source(core_raw,settings,facility)
    availability=extras.get('trainer_availability.csv')
    if availability is not None:read_availability(availability) # explicitly validated, never silently dropped
    rules=exceptions_from_csv(extras['calendar_exceptions.csv']) if 'calendar_exceptions.csv' in extras else {}
    history,_=read_and_validate_panel(prepared['panel_bytes']);origin=pd.Timestamp(settings.start).to_period('M').to_timestamp();known=history.loc[history.month<origin,['month','active_members']].drop_duplicates('month').dropna()
    if known.empty:raise ValueError('No completed membership history before this plan. Ask the provider to include completed-month counts.')
    last=known.sort_values('month').iloc[-1];summary=['Operating history validated',f'{len(history):,} historical half-hours',f'History ends {history.block_start_dt.max():%b %d, %Y}']
    summary.extend(n.replace('.csv','').replace('_',' ').capitalize()+' loaded' for n in sorted(extras))
    summary.extend(n.replace('_',' ').capitalize()+' available' for n in prepared['context'].get('optional_tables',{}))
    summary.extend(prepared['context'].get('optional_warnings',[]))
    if not extras and not prepared['context'].get('optional_tables'):summary.append('No optional tables supplied; staffing remains available')
    return dict(panel_bytes=prepared['panel_bytes'],raw_for_pipeline=core_raw,availability_bytes=availability,exceptions=rules,summary=summary,context=prepared['context'],effective_history=dict(count=int(last.active_members),source_month=str(last.month.date())))

def _manual_count(basis,count):
    if basis not in ('history','manual'):raise ValueError('Choose completed-month history or an explicitly confirmed current count.')
    if basis=='history':return None
    if isinstance(count,(str,bool)) or count is None or not np.isfinite(count) or count<=0 or int(count)!=count:raise ValueError('Confirm a positive whole-number current membership count.')
    return int(count)

def generate(settings,raw,facility,membership_basis='history',active_members=None,exceptions=None):
    from practicum.location_planning import run_location_pipeline
    manual=_manual_count(membership_basis,active_members);p=prepare_upload(raw,settings,facility)
    rules=normalize_exceptions(dict(p['exceptions'],**(exceptions or {})))
    run=run_location_pipeline(settings,p['raw_for_pipeline'],availability_source=p['availability_bytes'],facility=facility,active_members=manual,exceptions=rules)
    run['location_context'].update(effective_membership=dict(basis=membership_basis,count=manual if manual is not None else p['effective_history']['count'],source_month=None if manual is not None else p['effective_history']['source_month']),adapter_input_sha256=hashlib.sha256(raw).hexdigest(),loaded_capabilities=p['summary'],facility_display_name=next((x['label'] for x in profiles().values() if x['id']==facility.location_id),facility.location_id))
    run['calendar_exceptions']=rules
    return run

def _namespace(facility_id,demo,root=ROOT):return Path(root)/'outputs/v20_plans'/('demo' if demo else 'live')/_key(facility_id)

def _is_demo(context):return context.get('dataset_kind')=='synthetic'

def save_plan(run,demo=False,root=ROOT):
    import sequential_replanning_v101 as seq
    ctx=run.get('location_context') or {};fid=ctx.get('location_id','westfield')
    if _is_demo(ctx)!=bool(demo):raise ValueError('Synthetic and operational plan storage must remain separate.')
    base=_namespace(fid,demo,root)/'outputs/stage2_runs';base.mkdir(parents=True,exist_ok=True);name=datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:12];pending=base/('.pending_'+uuid.uuid4().hex);pending.mkdir();folder=base/name
    try:
        for key in seq.KEYS:run[key].to_csv(pending/(key+'.csv'),index=False)
        meta=dict(settings=asdict(run['settings']),warnings=run['warnings'],location_context=ctx,audit=run.get('audit',{}),calendar_exceptions=run.get('calendar_exceptions',{}),historical_or_demo=bool(demo or run['settings'].stale_data_demo_override),approval_status='DRAFT_NOT_APPROVED',created_utc=datetime.now(timezone.utc).isoformat())
        (pending/'notes.json').write_text(json.dumps(meta,indent=2,default=str));pending.rename(folder)
    except BaseException:
        shutil.rmtree(pending);raise
    return folder

def plan_choices(facility_id,demo=False,root=ROOT):
    import sequential_replanning_v101 as seq
    found=[]
    for native_root in (_namespace(facility_id,demo,root),Path(root)):
        for p in seq.plans(native_root):
            try:
                ctx=json.loads((p/'notes.json').read_text()).get('location_context') or {}
                if ctx.get('location_id','westfield')==facility_id and _is_demo(ctx)==bool(demo):found.append(p)
            except (OSError,ValueError,KeyError):continue
    return sorted(set(found),key=lambda p:p.name,reverse=True)

def load_plan(folder,facility_id,demo=False,root=ROOT):
    import sequential_replanning_v101 as seq
    folder=Path(folder)
    if folder not in plan_choices(facility_id,demo,root):raise ValueError('Choose a complete plan for the selected facility and mode.')
    native_root=_namespace(facility_id,demo,root)
    if folder not in seq.plans(native_root):native_root=Path(root)
    run,hashes=seq.load(folder,native_root);ctx=run.get('location_context') or {}
    if ctx.get('location_id','westfield')!=facility_id or _is_demo(ctx)!=bool(demo):raise ValueError('Saved plan belongs to another facility or mode.')
    return run,hashes

def friendly_plan_label(folder,facility_id=None,demo=False,root=ROOT):
    from gm_guidance_v18 import scenario_label
    try:
        meta=json.loads((Path(folder)/'notes.json').read_text());s=meta['settings'];ctx=meta.get('location_context') or {};start=pd.Timestamp(s['start']);label=ctx.get('facility_display_name') or profiles(root).get(ctx.get('location_id','westfield'),{}).get('label','Facility')
        status='Synthetic demo' if _is_demo(ctx) else ('Historical demonstration' if meta.get('historical_or_demo') or s.get('stale_data_demo_override') else 'Proposed draft')
        return f"{label} · {start:%b %d}–{start+pd.Timedelta(days=27):%b %d, %Y} · {scenario_label(s['quantile'])} · {s['policy']} · {status}"
    except (OSError,ValueError,KeyError):return 'Unavailable saved plan — ask support to check its integrity'

def timeline(old):
    start=pd.Timestamp(old['settings'].start)
    labels=['Completed week','Protected week one','Protected week two','Editable future week','Newly added week']
    return [dict(treatment=label,start=str((start+pd.Timedelta(days=7*i)).date()),end=str((start+pd.Timedelta(days=7*i+6)).date())) for i,label in enumerate(labels)]

def revise(old,raw,membership_basis='retain',active_members=None,approved=False,exceptions=None,source='selected plan',now=None):
    import sequential_replanning_v101 as seq
    ctx=old.get('location_context') or {};tag='synthetic_test' if _is_demo(ctx) and ctx.get('location_validation')=='synthetic_test' else ctx.get('location_validation','historical_reference');facility=Facility(ctx.get('location_id','westfield'),ctx.get('timezone','America/Indiana/Indianapolis'),tag);settings=replace(old['settings'],start=str((pd.Timestamp(old['settings'].start)+pd.Timedelta(days=7)).date()))
    p=prepare_upload(raw,settings,facility)
    from operational_views_v22 import validate_revision_context
    validate_revision_context(old,p['context'],now=now)
    if p['availability_bytes'] is not None:raise ValueError('Optional trainer availability is supported for new plans. This committed headcount revision requires a native anonymous plan; review roster changes separately or create an approved new baseline.')
    if membership_basis=='retain':
        manual=ctx.get('active_members_assumption');basis='manual' if manual is not None else 'history'
    else:basis=membership_basis;manual=_manual_count(basis,active_members)
    rules=normalize_exceptions(dict(p['exceptions'],**(exceptions or {})))
    result=seq.replan(old,p['raw_for_pipeline'],approved=approved,source=source,exceptions=rules,active_members=manual)
    # A historical research draft must remain a replay after a native revision.
    # This flag is presentation/eligibility context, not a changed staffing rule.
    if old['settings'].stale_data_demo_override:
        result['run']['settings']=replace(result['run']['settings'],stale_data_demo_override=True)
    result['run']['location_context']['effective_membership']=dict(basis=basis,count=int(manual) if manual is not None else p['effective_history']['count'],source_month=None if manual is not None else p['effective_history']['source_month'])
    result['run']['location_context']['loaded_capabilities']=p['summary'];result['run']['warnings'].extend(p['context'].get('optional_warnings',[]));return result

def save_revision(result,demo=False,root=ROOT):
    import sequential_replanning_v101 as seq
    ctx=result['run'].get('location_context') or {}
    if _is_demo(ctx)!=bool(demo):raise ValueError('Synthetic and operational revisions must remain separate.')
    return seq.save(result,_namespace(ctx.get('location_id','westfield'),demo,root))
