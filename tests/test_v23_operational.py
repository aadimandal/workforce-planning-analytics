"""Operational date/mode gates, truthful chart geometry and resource cardinality."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import sys,unittest
import pandas as pd
from operational_views_v22 import revision_context,validate_revision_context,capacity_outlook,policy_timing,readiness_reasons
from practicum.stage2_engine import Settings


def plan(start='2026-11-16',replay=False,kind='historical',zone='America/Indiana/Indianapolis'):
    return dict(settings=Settings(start=start,stale_data_demo_override=replay),location_context=dict(dataset_kind=kind,timezone=zone))


class ChronologyTests(unittest.TestCase):
    def test_future_preview_is_not_completed_or_eligible(self):
        x=revision_context(plan(),now='2026-11-17T18:00:00Z')
        self.assertEqual(x['rows'][0]['Planning week'],'Prior week at revision');self.assertFalse(x['eligible']);self.assertEqual(x['decision'],'2026-11-23')
    def test_current_local_date_is_eligible(self):
        x=revision_context(plan(),now='2026-11-23T05:00:00Z');self.assertTrue(x['eligible']);self.assertEqual(x['rows'][0]['Planning week'],'Completed week')
    def test_facility_timezone_boundary(self):
        self.assertFalse(revision_context(plan(zone='America/Chicago'),now='2026-11-23T05:15:00Z')['eligible'])
        self.assertTrue(revision_context(plan(),now='2026-11-23T05:15:00Z')['eligible'])
    def test_backend_rejects_premature_operational_revision(self):
        with self.assertRaisesRegex(ValueError,'preview'):validate_revision_context(plan(),{'dataset_kind':'historical'},now='2026-11-17')
    def test_historical_and_synthetic_replay_retained(self):
        for r in (plan(replay=True),plan(kind='synthetic')):
            self.assertTrue(validate_revision_context(r,{'dataset_kind':r['location_context']['dataset_kind']},now='2026-11-01')['eligible'])
    def test_demo_cannot_become_live_or_reverse(self):
        for old,new in [(plan(kind='synthetic'),{'dataset_kind':'historical'}),(plan(),{'dataset_kind':'synthetic'})]:
            with self.assertRaisesRegex(ValueError,'cannot be mixed'):validate_revision_context(old,new,now='2026-12-01')
    def test_incomplete_cutoff_rejected(self):
        with self.assertRaisesRegex(ValueError,'cutoff precedes'):validate_revision_context(plan(),{'dataset_kind':'historical','export_cutoff':'2026-11-22T23:59:00-05:00'},now='2026-11-23T12:00Z')
    def test_reasons_show_file_and_membership(self):
        self.assertEqual(readiness_reasons('Upload history','Enter membership','Upload history',None),['Upload history','Enter membership'])




class PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_sequential_v101 as fixture
        fixture.SequentialV101Tests.setUpClass();cls.sample=fixture.SequentialV101Tests.old
    def test_capacity_pressure_uses_uncapped_need(self):
        r=deepcopy(self.sample);r['settings']=replace(r['settings'],capacity=8);r['coverage']['required_trainers']=10;x=capacity_outlook(r)
        self.assertEqual(x['trainer_limit'],8);self.assertEqual(x['staffing_headroom'],8-x['peak_recommended']);self.assertEqual(x['above_capacity_hours'],112);self.assertEqual(x['above_capacity_trainer_hours'],224)
    def test_daily_bars_have_explicit_zero_end_and_vertical_orientation(self):
        from chart_views_v202 import daily_profile,profile_chart
        spec=profile_chart(daily_profile(self.sample,self.sample['settings'].start),8).to_dict();bar=spec['layer'][0]
        self.assertEqual(bar['mark']['orient'],'vertical');self.assertEqual(bar['encoding']['y2']['datum'],0);self.assertEqual(bar['encoding']['y']['scale']['domain'][0],0);self.assertIn('strokeDash',spec['layer'][2]['mark'])
    def test_weekly_text_labels_use_actual_paid_totals(self):
        from chart_views_v202 import weekly_chart,weekly_summary
        spec=weekly_chart(self.sample).to_dict();self.assertEqual(spec['layer'][1]['encoding']['text']['field'],'modeled_paid_hours');self.assertAlmostEqual(weekly_summary(self.sample).modeled_paid_hours.sum(),self.sample['weekly'].modeled_paid_hours.sum())
    def test_policy_timing_matches_native_row_definition_and_boundaries(self):
        r={'settings':Settings(start='2026-11-02'),'schedules':pd.DataFrame({'scenario':'q90','policy':'Cost-efficient',
            'shift_start':pd.to_datetime(['2026-11-02 16:00','2026-11-02 16:30','2026-11-02 18:30','2026-11-02 19:00','2026-11-07 17:00'])})}
        self.assertEqual(policy_timing(r,'q90','Cost-efficient')['late_weekday_active_block_starts'],2);self.assertIsNone(policy_timing(r,'q90','Peak-ready'))
    def test_calendar_shortage_has_text_not_only_color(self):
        from chart_views_v202 import matrix_html
        r=deepcopy(self.sample);r['coverage']['required_trainers']=10
        html=matrix_html(r,r['settings'].start);self.assertIn('Gap ',html);self.assertIn('Closed',html);self.assertIn('shortage',html)

class FormPersistenceTests(unittest.TestCase):
    def test_legacy_download_key_is_not_restored_as_writable_state(self):
        from streamlit.testing.v1 import AppTest
        code="""import streamlit as st
from v20_workspace import _restore_ui,_remember_ui
st.session_state['v20_form_values']={'v20_demo_westfield_update_excel':False,'v20_demo_westfield_q':'q90'}
_restore_ui()
st.download_button('Revised Excel',b'synthetic',key='v20_demo_westfield_update_excel')
_remember_ui()
assert 'v20_demo_westfield_update_excel' not in st.session_state['v20_form_values']
assert st.session_state['v20_demo_westfield_q']=='q90'
"""
        a=AppTest.from_string(code).run();self.assertFalse(a.exception,str(a.exception));a.run();self.assertFalse(a.exception,str(a.exception))
    def test_review_authority_is_never_replayed_from_form_cache(self):
        from v20_workspace import _persistent_form_key
        self.assertFalse(_persistent_form_key('v20_demo_westfield_update_authority_token'))
        self.assertFalse(_persistent_form_key('v20_demo_westfield_update_excel'))
        self.assertTrue(_persistent_form_key('v20_demo_westfield_q'))

if __name__=='__main__':unittest.main()
