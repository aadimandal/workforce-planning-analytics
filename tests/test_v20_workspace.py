"""Manager UI contracts; real HGB/MILP is independently exercised by validate_v20.py."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import json
from streamlit.testing.v1 import AppTest
import v20_planning as service
from test_setup_v4 import DummyModel
ROOT=Path(__file__).resolve().parents[1]
class WorkspaceTests(unittest.TestCase):
 def app(self):
  a=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=60).run();a.button(key='nav_'+'Setup & Run').click().run();self.assertFalse(a.exception,str(a.exception));return a
 def test_create_has_exactly_one_uploader_and_reason_when_disabled(self):
  a=self.app();self.assertEqual(len(a.get('file_uploader')),1);self.assertTrue(a.button(key='v4_generate').disabled);self.assertTrue(any('Upload one' in x.value for x in a.info))
 def test_demo_ready_without_upload_or_unconfirmed_manual_value(self):
  a=self.app();a.radio(key='v20_action').set_value('Try demo').run();self.assertFalse(a.exception);self.assertEqual(len(a.get('file_uploader')),0);self.assertFalse(a.button(key='v4_generate').disabled);self.assertFalse(any(x.key.endswith('_members') for x in a.number_input));self.assertTrue(any('350' in x.value and 'October' in x.value for x in a.caption))
 def test_manual_membership_requires_entry(self):
  a=self.app();a.radio(key='v20_action').set_value('Try demo').run();a.radio(key='v20_demo_westfield_basis').set_value('Enter my current membership count').run();self.assertTrue(a.button(key='v4_generate').disabled);a.number_input(key='v20_demo_westfield_members').set_value(321).run();self.assertFalse(a.button(key='v4_generate').disabled);self.assertTrue(any('321' in x.value for x in a.caption))
 def test_mode_survives_navigation_without_contaminating_live_settings(self):
  a=self.app();a.radio(key='v20_action').set_value('Try demo').run();a.button(key='nav_'+'Overview').click().run();a.button(key='nav_'+'Setup & Run').click().run();self.assertEqual(a.radio(key='v20_action').value,'Try demo');a.radio(key='v20_action').set_value('Create a new plan').run();self.assertEqual(len(a.get('file_uploader')),1);self.assertTrue(a.button(key='v4_generate').disabled)
 def test_other_location_starts_without_westfield_rules(self):
  a=self.app();a.selectbox(key='v20_facility_live').set_value('st_louis').run();self.assertFalse(a.exception);self.assertIsNone(a.number_input(key='v20_live_st_louis_capacity').value);self.assertTrue(a.button(key='v4_generate').disabled);self.assertEqual(a.text_input(key='v20_live_st_louis_timezone').value,'America/Chicago')
 def test_invalid_operating_window_disables_generation(self):
  a=self.app();a.number_input(key='v20_live_westfield_weekday_close').set_value(13).run();self.assertFalse(a.exception);self.assertTrue(a.button(key='v4_generate').disabled);self.assertTrue(any('hours' in x.value.lower() for x in a.info))
 def test_no_raw_ingestion_in_manager_booking_page(self):
  a=self.app();a.button(key='nav_'+'Booking Review').click().run();self.assertEqual(len(a.get('file_uploader')),0);self.assertFalse(a.exception)
 def test_packaged_commercial_evidence_is_optional_and_facility_scoped(self):
  a=self.app();a.session_state['stage2_v2_run']=None;a.button(key='nav_'+'Business Impact').click().run();self.assertFalse(a.exception);self.assertTrue(any(x.label=='Reported sessions booked at capacity' for x in a.metric))
  a.button(key='nav_'+'Setup & Run').click().run();a.selectbox(key='v20_facility_live').set_value('st_louis').run();a.button(key='nav_'+'Business Impact').click().run();self.assertFalse(a.exception);self.assertFalse(any(x.label=='Reported sessions booked at capacity' for x in a.metric));self.assertTrue(any('unavailable for this facility' in x.value for x in a.info))
 def test_invalid_optional_business_evidence_is_unavailable(self):
  from v20_workspace import _commercial_evidence
  with TemporaryDirectory() as tmp:
   path=Path(tmp)/'evidence.json';self.assertIsNone(_commercial_evidence(path))
   for payload in ('{',json.dumps({}),json.dumps({'location_id':'st_louis'})):
    path.write_text(payload);self.assertIsNone(_commercial_evidence(path))
   valid=json.loads((ROOT/'app/assets/v20/commercial_evidence.json').read_text());path.write_text(json.dumps(valid));self.assertIsNotNone(_commercial_evidence(path))
   valid['capacity']['full_pct']='unavailable';path.write_text(json.dumps(valid));self.assertIsNone(_commercial_evidence(path))
 def test_current_plan_generation_and_two_updates_through_manager_ui(self):
  orig_save,orig_choices,orig_load,orig_revision=service.save_plan,service.plan_choices,service.load_plan,service.save_revision
  with TemporaryDirectory() as tmp,patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()),patch.object(service,'save_plan',side_effect=lambda run,demo=False:orig_save(run,demo,root=Path(tmp))),patch.object(service,'plan_choices',side_effect=lambda fid,demo=False,root=None:orig_choices(fid,demo,root=Path(tmp))),patch.object(service,'load_plan',side_effect=lambda p,fid,demo=False:orig_load(p,fid,demo,root=Path(tmp))),patch.object(service,'save_revision',side_effect=lambda out,demo=False:orig_revision(out,demo,root=Path(tmp))):
   a=self.app();a.radio(key='v20_action').set_value('Try demo').run();a.button(key='v4_generate').click().run();self.assertFalse(a.exception,str(a.exception));self.assertFalse(a.error,[x.value for x in a.error]);self.assertEqual(len(a.get('download_button')),1);source=orig_choices('westfield',True,Path(tmp))[0];original=(source/'notes.json').read_bytes()
   run=a.session_state['stage2_v2_run'];self.assertEqual(run['location_context']['dataset_kind'],'synthetic');self.assertTrue(any('SYNTHETIC' in w for w in run['warnings']))
   a.radio(key='v20_demo_action').set_value('Update a saved demo plan').run();self.assertEqual(len(a.get('file_uploader')),0);self.assertEqual(a.selectbox(key='v20_demo_westfield_update_choice').value,('q90','Cost-efficient'))
   for expected in ('2026-11-09','2026-11-16'):
    self.assertFalse(a.exception,str(a.exception));self.assertFalse(a.error,[x.value for x in a.error]);self.assertTrue(a.button(key='v101_run').disabled)
    [x for x in a.checkbox if 'reviewed' in x.label][0].check().run();a.button(key='v101_run').click().run();self.assertFalse(a.exception,str(a.exception));self.assertFalse(a.error,[x.value for x in a.error]);result=a.session_state['v20_demo_westfield_update_proposed'][1];self.assertEqual(result['decision'],expected);self.assertEqual(len(a.get('download_button')),1)
    a.button(key='v101_save').click().run();self.assertFalse(a.exception,str(a.exception));self.assertFalse(a.error,[x.value for x in a.error])
   self.assertEqual((source/'notes.json').read_bytes(),original);self.assertEqual(len(orig_choices('westfield',True,Path(tmp))),3)
if __name__=='__main__':unittest.main()
