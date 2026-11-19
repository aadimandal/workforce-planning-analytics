"""Synthetic V18 episode gates, independent formulations and manager flow checks."""
from pathlib import Path
import tempfile,unittest,json
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
from gm_guidance_v18 import recovery_message
ROOT=Path(__file__).resolve().parents[1]
class ManagerTests(unittest.TestCase):
    def test_recovery_contains_action(self):
        self.assertIn('provider',recovery_message('missing columns'));self.assertIn('single-facility',recovery_message('wrong facility'));self.assertIn('baseline',recovery_message('committed calendar changed'))
    def test_first_time_guidance_and_example(self):
        app=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=30).run();app.button(key='nav_'+'Setup & Run').click().run();self.assertFalse(app.exception,str(app.exception));self.assertEqual(app.segmented_control(key='v20_live_westfield_q').value,'q90');self.assertTrue(app.button(key='v4_generate').disabled);self.assertEqual(len(app.get('file_uploader')),1);app.radio(key='v20_action').set_value('Try demo').run();self.assertEqual(len(app.get('file_uploader')),0);self.assertFalse(app.button(key='v4_generate').disabled)
    def test_invalid_timezone_actionable_and_prior_run_not_overwritten(self):
        app=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=30).run();app.button(key='nav_'+'Setup & Run').click().run();app.text_input(key='v20_live_westfield_timezone').set_value('not/a_zone').run();self.assertFalse(app.exception);self.assertTrue(any('timezone' in x.value for x in list(app.info)+list(app.error)));self.assertTrue(app.button(key='v4_generate').disabled)
    def test_other_facility_membership_isolation(self):
        app=AppTest.from_string("import streamlit as st\nst.session_state['stage2_v2_run']={'location_context':{'location_id':'other'}}\nfrom gm_guidance_v18 import membership_panel\nmembership_panel()").run();self.assertFalse(app.exception);self.assertEqual(len(app.metric),0);self.assertTrue(any('not shown' in x.value for x in app.info))
    def test_missing_optional_membership_is_not_zero(self):
        with patch('pathlib.Path.glob',return_value=iter([])):
            app=AppTest.from_string('from gm_guidance_v18 import membership_panel\nmembership_panel()').run()
        self.assertFalse(app.exception);self.assertEqual(len(app.metric),0);self.assertTrue(any('unavailable' in x.value for x in app.info))
if __name__=='__main__':unittest.main()

