"""Product routing and preview safety, retaining native computational protections."""
from pathlib import Path
import unittest
from streamlit.testing.v1 import AppTest
import test_sequential_v101 as fixtures
from product_design_v201 import NAV_LABELS,STRATEGIES
from gm_guidance_v18 import scenario_label
from manager_plan_export import available_choices
ROOT=Path(__file__).resolve().parents[1]
class ProductTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):fixtures.SequentialV101Tests.setUpClass();cls.sample=fixtures.SequentialV101Tests.old
 def app(self):return AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=60).run()
 def test_five_primary_pages_and_secondary_help(self):
  a=self.app();self.assertEqual([a.button(key='nav_'+x).label for x in NAV_LABELS],list(NAV_LABELS.values()))
  for page in NAV_LABELS:
   a.button(key='nav_'+page).click().run();self.assertFalse(a.exception,str(a.exception))
  a.button(key='v201_help_button').click().run();self.assertFalse(a.exception);self.assertTrue(any(x.value=='Technical Evidence' for x in a.subheader));self.assertTrue(any('V23' in x.value for x in a.caption));a.button(key='v201_back').click().run();self.assertFalse(a.exception);self.assertFalse(a.session_state['v201_help'])
 def test_comparison_is_in_overview_and_does_not_change_active_plan(self):
  a=self.app();a.session_state['stage2_v2_run']=self.sample;a.run();before=a.session_state['stage2_v2_run']['settings'];a.segmented_control(key='v201_view').set_value('Compare other staffing options').run();self.assertFalse(a.exception,str(a.exception));self.assertEqual(len(a.selectbox(key='v201_compare_pair').options),len(available_choices(self.sample)));a.selectbox(key='v201_compare_pair').set_value(sorted(available_choices(self.sample))[-1]).run();self.assertFalse(a.exception);self.assertEqual(a.session_state['stage2_v2_run']['settings'],before);self.assertEqual(a.session_state['v2_nav'],'Overview');self.assertTrue(any('Preview only' in x.value for x in a.caption))
 def test_strategy_mapping_and_explanations(self):
  self.assertEqual(list(STRATEGIES),['q80','q90','q95'])
  a=self.app();a.button(key='nav_'+'Setup & Run').click().run();a.radio(key='v20_action').set_value('Try demo').run()
  for q in STRATEGIES:
   a.segmented_control(key='v20_demo_westfield_q').set_value(q).run();self.assertFalse(a.exception);self.assertEqual(a.segmented_control(key='v20_demo_westfield_q').value,q);self.assertEqual(STRATEGIES[q][1],scenario_label(q));self.assertTrue(any('does not guarantee' in x.value for x in a.caption))
 def test_overview_update_action_keeps_demo_scope(self):
  a=self.app();a.session_state['stage2_v2_run']=dict(self.sample,location_context={'location_id':'westfield','dataset_kind':'synthetic'});a.run();a.button(key='v201_update').click().run();self.assertFalse(a.exception);self.assertEqual(a.session_state['v2_nav'],'Setup & Run');self.assertEqual(a.radio(key='v20_action').value,'Try demo');self.assertEqual(a.radio(key='v20_demo_action').value,'Update a saved demo plan')
if __name__=='__main__':unittest.main()
