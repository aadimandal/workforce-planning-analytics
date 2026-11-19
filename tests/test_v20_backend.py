"""One-file input, saved-plan scope and explicit membership routing safeguards."""
from contextlib import closing
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import json,tempfile,unittest,zipfile
from unittest.mock import patch
import pandas as pd
from openpyxl import load_workbook
import v20_planning as manager
from practicum.provider_contract import Facility
from practicum.stage2_engine import Settings,read_and_validate_panel
from manager_plan_export import manager_excel_bytes


def westfield():
    p=manager.profile('westfield')
    return Settings(start='2026-11-02',stale_data_demo_override=True,compare_all_quantiles=False,compare_policies=False,**p['settings']),Facility(p['id'],p['timezone'],p['validation_status'])

def package(raw,extras=None):
    f=pd.read_csv(BytesIO(raw),dtype='string');buffer=BytesIO()
    meta=dict(schema_version='sogility.commercial-package/1.0',location_id=str(f.location_id.iloc[0]),timezone=str(f.location_timezone.iloc[0]),export_cutoff=str(f.export_cutoff.iloc[0]),dataset_kind='synthetic')
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json',json.dumps(meta));z.writestr('operating_history.csv',raw)
        for name,value in (extras or {}).items():z.writestr(name,value)
    return buffer.getvalue()

class V20PackageTests(unittest.TestCase):
    def setUp(self):self.settings,self.facility=westfield();self.raw=manager.demo_payload('westfield')
    def test_one_csv_and_original_zip_have_same_operating_observations(self):
        csv=manager.prepare_upload(self.raw,self.settings,self.facility);z=manager.prepare_upload(package(self.raw),self.settings,self.facility)
        self.assertEqual(csv['panel_bytes'],z['panel_bytes']);self.assertEqual(csv['effective_history'],z['effective_history'])
    def test_no_file_does_not_fall_back_to_private_history(self):
        with self.assertRaisesRegex(ValueError,'Upload one'):manager.prepare_upload(None,self.settings,self.facility)
    def test_wrong_facility_provider_rejected(self):
        with self.assertRaises(ValueError):manager.prepare_upload(self.raw,self.settings,Facility('other','America/Chicago'))
    def test_unknown_package_file_not_silently_ignored(self):
        with self.assertRaisesRegex(ValueError,'unknown|approved'):manager.prepare_upload(package(self.raw,{'unrecognized.csv':b'x\n1\n'}),self.settings,self.facility)
    def test_optional_availability_routes_with_same_single_package(self):
        raw=b'trainer_id,available_start_dt,available_end_dt\nA,2026-11-02 14:00,2026-11-02 20:00\n'
        p=manager.prepare_upload(package(self.raw,{'trainer_availability.csv':raw}),self.settings,self.facility)
        self.assertEqual(p['availability_bytes'],raw);self.assertTrue(any('Trainer availability loaded' in x for x in p['summary']))
    def test_bad_optional_calendar_fails_clearly(self):
        with self.assertRaises(ValueError):manager.prepare_upload(package(self.raw,{'calendar_exceptions.csv':b'date,closed,open,close\n2026-11-10,false,14:15,17:30\n'}),self.settings,self.facility)
    def test_current_month_membership_cannot_become_historical_actual(self):
        with self.assertRaisesRegex(ValueError,'completed'):manager.prepare_upload(package(self.raw,{'monthly_membership.csv':b'month,active_members\n2026-11-01,321\n'}),self.settings,self.facility)
    def test_optional_historical_membership_applies_with_recomputed_growth(self):
        base=manager.prepare_upload(self.raw,self.settings,self.facility);count=base['effective_history']['count']+10
        p=manager.prepare_upload(package(self.raw,{'monthly_membership.csv':f'month,active_members\n2026-10-01,{count}\n'.encode()}),self.settings,self.facility)
        h,_=read_and_validate_panel(p['panel_bytes']);self.assertTrue(h.loc[h.month.eq('2026-10-01'),'active_members'].eq(count).all());self.assertEqual(p['effective_history']['count'],count)
    def test_invalid_optional_analytics_does_not_disable_staffing(self):
        p=manager.prepare_upload(package(self.raw,{'membership_episode.csv':b'bad\n1\n'}),self.settings,self.facility)
        self.assertTrue(p['panel_bytes']);self.assertTrue(any('disabled' in x for x in p['summary']))

class V20MembershipRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import practicum.location_planning as location
        cls.settings,cls.facility=westfield()
        with patch.object(location,'membership_forecast',wraps=location.membership_forecast) as actual:
            cls.manual=manager.generate(cls.settings,manager.demo_payload('westfield'),cls.facility,membership_basis='manual',active_members=321)
            cls.calls=list(actual.call_args_list)
    def test_current_count_reaches_real_forecasting_call(self):
        self.assertTrue(any((len(c.args)>3 and c.args[3]==321) or c.kwargs.get('active_members')==321 for c in self.calls));self.assertEqual(self.manual['location_context']['effective_membership']['count'],321)
    def test_manual_input_needs_positive_explicit_value(self):
        for count in (None,0,-1,1.5):
            with self.assertRaises(ValueError):manager.generate(self.settings,manager.demo_payload('westfield'),self.facility,membership_basis='manual',active_members=count)
    def test_demo_saved_plans_are_separate_and_wrong_facility_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=manager.save_plan(self.manual,demo=True,root=root)
            self.assertIn(folder,manager.plan_choices('westfield',demo=True,root=root));self.assertNotIn(folder,manager.plan_choices('westfield',demo=False,root=root));self.assertNotIn(folder,manager.plan_choices('demo_lakeside',demo=True,root=root))
            with self.assertRaises(ValueError):manager.load_plan(folder,'demo_lakeside',demo=True,root=root)
            loaded,hashes=manager.load_plan(folder,'westfield',demo=True,root=root);self.assertEqual(loaded['location_context']['effective_membership']['count'],321)
            label=manager.friendly_plan_label(folder,root=root);self.assertNotIn(folder.name,label);self.assertNotIn('outputs/',label);self.assertIn('Synthetic demo',label)
    def test_real_generated_excel_has_readable_facility_and_applied_count(self):
        with closing(load_workbook(BytesIO(manager_excel_bytes(self.manual,'q90','Cost-efficient')),read_only=True,data_only=True)) as wb:
            self.assertEqual(wb['Start Here']['C23'].value,manager.profile('westfield')['label']);self.assertEqual(wb['Start Here']['C26'].value,321)

if __name__=='__main__':unittest.main()
