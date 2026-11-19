"""Provider ingestion, location isolation and unchanged-engine integration."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from practicum.stage2_engine import Settings,read_and_validate_panel
from practicum.provider_contract import Facility,accept_csv,provider_fixture
from practicum.replanning_validation import operating_slots
from practicum.location_planning import run_location_pipeline,save_location_run
from openpyxl import load_workbook
from manager_plan_export import manager_excel_bytes

def history(end='2026-11-02'):
    stamps=operating_slots(Settings(start='2026-01-05'),days=(pd.Timestamp(end)-pd.Timestamp('2026-01-05')).days)
    f=pd.DataFrame(dict(block_start_dt=stamps,core_registrations_load=4+(np.arange(len(stamps))%12),active_members=200.,membership_change_1m=0.,membership_change_3m=0.,membership_change_6m=0.))
    return f

class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.s=Settings(start='2026-11-02',stale_data_demo_override=True,compare_all_quantiles=False,compare_policies=False)
        self.f=provider_fixture(history(),self.s,cutoff='2026-11-02T00:00:00-05:00')
    def accept(self,f=None,**kwargs):return accept_csv((self.f if f is None else f).to_csv(index=False).encode(),self.s,**kwargs)
    def test_complete_direct_format(self):
        x=self.accept();h,_=read_and_validate_panel(x['panel_bytes']);self.assertEqual(len(h),len(self.f));self.assertTrue(x['context']['historical_membership_verified_by_adapter'])
    def test_legacy_accepted(self):
        x=accept_csv(history().to_csv(index=False).encode(),self.s);self.assertEqual(x['context']['input_kind'],'legacy_prepared')
    def test_missing_record_not_zero(self):
        with self.assertRaisesRegex(ValueError,'grid'):self.accept(self.f.iloc[1:])
        f=self.f.copy();f.loc[0,'core_registrations_load']=0;self.assertEqual(pd.read_csv(BytesIO(self.accept(f)['panel_bytes'])).core_registrations_load.iloc[0],0)
    def test_duplicates_and_mixed_location(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):self.accept(pd.concat([self.f,self.f.iloc[:1]]))
        f=self.f.copy();f.loc[0,'location_id']='other'
        with self.assertRaises(ValueError):self.accept(f)
    def test_wrong_timezone_and_offset(self):
        with self.assertRaises(ValueError):self.accept(self.f.assign(location_timezone='America/Chicago'))
        f=self.f.copy();f.loc[0,'block_start_dt']=f.block_start_dt.iloc[0][:-6]+'+00:00'
        with self.assertRaisesRegex(ValueError,'offset'):self.accept(f)
    def test_naive_future_and_version_rejected(self):
        for f in [self.f.assign(block_start_dt=self.f.block_start_dt.str[:19]),self.f.assign(export_cutoff='2099-01-01T00:00:00Z'),self.f.assign(schema_version='unknown')]:
            with self.assertRaises(ValueError):self.accept(f)
    def test_incomplete_month_no_actuals(self):
        f=self.f.copy();mask=f.block_start_dt.str.startswith('2026-11');f.loc[mask,'active_members']=300
        # Fixture ends Nov 1, so November's unfinished state must remain blank.
        with self.assertRaisesRegex(ValueError,'incomplete'):self.accept(f)
    def test_fraction_units_and_month_consistency(self):
        f=self.f.copy();f.loc[f.block_start_dt.str.startswith('2026-08'),'membership_change_1m']=10
        with self.assertRaisesRegex(ValueError,'fractional'):self.accept(f)
        f=self.f.copy();f.loc[0,'active_members']=201
        with self.assertRaisesRegex(ValueError,'consistent'):self.accept(f)
    def test_invalid_counts_missing_columns_and_pii(self):
        for f in [self.f.assign(core_registrations_load=-1),self.f.drop(columns='active_members'),self.f.assign(email='private@example.invalid')]:
            with self.assertRaises(ValueError):self.accept(f)
    def test_target_definition_cannot_silently_change(self):
        with self.assertRaisesRegex(ValueError,'load definition'):self.accept(self.f.assign(load_definition='unbuffered_membership_athletes_v2'))
    def test_calendar_holiday_distinct_from_missing(self):
        s=replace(self.s,closed_dates=('2026-10-01',));f=self.f[~self.f.block_start_dt.str.startswith('2026-10-01')]
        self.assertTrue(accept_csv(f.to_csv(index=False).encode(),s)['context'])
    def test_historical_calendar_can_describe_past_shorter_hours(self):
        import json
        f=self.f.copy();mask=f.block_start_dt.str.startswith('2026-10-01');hours=pd.to_datetime(f.block_start_dt,utc=True).dt.tz_convert('America/Indiana/Indianapolis').dt.hour
        f=f[~mask|(hours<15)].assign(historical_calendar_json=json.dumps({'2026-10-01':{'open':'14:00','close':'15:00'}}))
        self.assertEqual(len(pd.read_csv(BytesIO(self.accept(f)['panel_bytes']))),len(self.f)-10)
        with self.assertRaises(ValueError):self.accept(self.f.assign(historical_calendar_json='[]'))
    def test_synthetic_needs_demo_and_new_location_needs_validation(self):
        with self.assertRaisesRegex(ValueError,'demonstration'):run_location_pipeline(replace(self.s,stale_data_demo_override=False),self.f.to_csv(index=False).encode())
        f=self.f.assign(location_id='other')
        with self.assertRaises(ValueError):run_location_pipeline(replace(self.s,stale_data_demo_override=False),f.to_csv(index=False).encode(),facility=Facility('other'))
    def test_forward_assumption_and_two_revisions(self):
        from sequential_replanning_v101 import select,replan,load,save
        from test_setup_v4 import DummyModel
        with patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()),patch('practicum.backtest_athlete_quantile_load.build_quantile_model',return_value=DummyModel()):
            old=run_location_pipeline(self.s,self.f.to_csv(index=False).encode(),active_members=250)
            self.assertEqual(old['location_context']['active_members_assumption'],250)
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                with patch('practicum.stage2_engine.RUNS',root/'outputs/stage2_runs'):folder=save_location_run(old)
                loaded,_=load(folder,root);old=select(loaded,'q90','Cost-efficient')
                self.assertEqual(old['location_context']['location_id'],'westfield')
                for decision in ('2026-11-09','2026-11-16'):
                    f=provider_fixture(history(decision),self.s,cutoff=decision+'T00:00:00-05:00')
                    result=replan(old,f.to_csv(index=False).encode(),approved=True,active_members=1000)
                    self.assertTrue((result['run']['forecast'].q90==10).all())
                    committed=old['coverage'].loc[(old['coverage'].block_start_dt>=pd.Timestamp(decision))&(old['coverage'].block_start_dt<pd.Timestamp(decision)+pd.Timedelta(days=14)),['block_start_dt','scheduled_trainers']].reset_index(drop=True)
                    revised=result['run']['coverage'].loc[result['run']['coverage'].block_start_dt<pd.Timestamp(decision)+pd.Timedelta(days=14),['block_start_dt','scheduled_trainers']].reset_index(drop=True)
                    pd.testing.assert_frame_equal(committed,revised,check_dtype=False)
                    self.assertEqual(result['metrics']['locked_changed'],0) if 'locked_changed' in result['metrics'] else None
                    folder=save(result,root);old=load(folder,root)[0]
                wb=load_workbook(BytesIO(manager_excel_bytes(old,'q90','Cost-efficient')),read_only=True,data_only=True)
                self.assertEqual(wb.worksheets[0].cell(1,7).value,'Location ID');self.assertEqual(wb.worksheets[0].cell(2,7).value,'westfield');wb.close()

    def test_month_roll_reveals_new_state_but_protects_known_facts(self):
        from sequential_replanning_v101 import replan
        from test_setup_v4 import DummyModel
        s=replace(self.s,start='2026-09-28')
        first=provider_fixture(history('2026-09-28'),s,cutoff='2026-09-28T00:00:00-04:00')
        refreshed=provider_fixture(history('2026-10-05'),s,cutoff='2026-10-05T00:00:00-04:00')
        with patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()):
            old=run_location_pipeline(s,first.to_csv(index=False).encode());new=replan(old,refreshed.to_csv(index=False).encode(),approved=True)['run']
            self.assertTrue(new['audit']['history_validation']['historical_prefix_verified'])
            self.assertEqual(set(new['forecast'].membership_feature_source_month),{pd.Timestamp('2026-09-01')})
            bad=refreshed.copy();bad.loc[0,'core_registrations_load']+=1
            with self.assertRaisesRegex(ValueError,'Earlier history changed'):replan(old,bad.to_csv(index=False).encode(),approved=True)
            bad=refreshed.copy();month=pd.to_datetime(bad.block_start_dt,utc=True).dt.tz_convert('America/Indiana/Indianapolis').dt.tz_localize(None).dt.to_period('M').dt.to_timestamp()
            bad.loc[month==pd.Timestamp('2026-08-01'),'active_members']=201
            states=bad[['active_members']].assign(month=month).drop_duplicates('month').set_index('month').active_members
            for value in month.unique():
                if pd.Timestamp(value)>=pd.Timestamp('2026-10-01'):continue
                for offset in (1,3,6):
                    prior=pd.Timestamp(value)-pd.DateOffset(months=offset)
                    if prior in states.index:bad.loc[month==value,f'membership_change_{offset}m']=states[value]/states[prior]-1
            with self.assertRaisesRegex(ValueError,'Earlier history changed'):replan(old,bad.to_csv(index=False).encode(),approved=True)

    def test_week_ahead_plan_can_append_originally_unobserved_tail(self):
        from sequential_replanning_v101 import replan
        from test_setup_v4 import DummyModel
        s=replace(self.s,start='2026-05-18')
        first=provider_fixture(history('2026-05-11'),s,cutoff='2026-05-11T00:00:00-04:00')
        fresh=provider_fixture(history('2026-05-25'),s,cutoff='2026-05-25T00:00:00-04:00')
        with patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()):
            old=run_location_pipeline(s,first.to_csv(index=False).encode())
            out=replan(old,fresh.to_csv(index=False).encode(),approved=True)
            self.assertTrue(out['run']['audit']['history_validation']['historical_prefix_verified'])

if __name__=='__main__':unittest.main()
