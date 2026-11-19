"""Chart transformations, calendar gaps, source integrity and financial scope."""
from copy import deepcopy
import unittest
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
import test_sequential_v101 as fixtures
from chart_views_v202 import coverage_view,calendar_cells,daily_profile,weekly_summary,heatmap,profile_chart,matrix_html,local_times
class ChartTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):fixtures.SequentialV101Tests.setUpClass();cls.source=fixtures.SequentialV101Tests.old
 def sample(self):return dict(self.source,coverage=self.source['coverage'].copy(),weekly=self.source['weekly'].copy())
 def test_actual_timestamps_preserved_and_sorted(self):
  r=self.sample();r['coverage']=r['coverage'].sample(frac=1,random_state=7);c=coverage_view(r);self.assertTrue(c.block_start_dt.is_monotonic_increasing);self.assertEqual(set(c.block_start_dt),set(pd.to_datetime(r['coverage'].block_start_dt)));self.assertTrue(c.block_start_dt.dt.hour.nunique()>1)
 def test_duplicate_interval_rejected(self):
  r=self.sample();r['coverage']=pd.concat([r['coverage'],r['coverage'].iloc[:1]]);
  with self.assertRaises(ValueError):coverage_view(r)
 def test_missing_interval_is_not_zero_or_closed(self):
  r=self.sample();t=pd.Timestamp(r['coverage'].iloc[3].block_start_dt);r['coverage']=r['coverage'].iloc[[i for i in range(len(r['coverage'])) if i!=3]];d=daily_profile(r,t.date());x=d[d.timestamp==t].iloc[0];self.assertEqual(x.status,'Missing');self.assertTrue(pd.isna(x.required));self.assertTrue(pd.isna(x.scheduled))
 def test_lines_split_across_missing_intervals(self):
  r=self.sample();t=pd.Timestamp(r['coverage'].iloc[3].block_start_dt);r['coverage']=r['coverage'][r['coverage'].block_start_dt!=t];d=daily_profile(r,t.date());before=d[d.timestamp==t-pd.Timedelta(minutes=30)].segment.iloc[0];after=d[d.timestamp==t+pd.Timedelta(minutes=30)].segment.iloc[0];self.assertNotEqual(before,after);self.assertIn('segment',str(profile_chart(d,r['settings'].capacity).to_dict()));self.assertEqual(profile_chart(d,r['settings'].capacity).to_dict()['layer'][0]['encoding']['y']['scale']['domain'][0],0)
 def test_closed_cells_are_explicit(self):
  r=self.sample();d=daily_profile(r,r['settings'].start);self.assertEqual(d[d.minute==0].status.iloc[0],'Closed');self.assertTrue(d[d.status=='Closed'].scheduled.isna().all())
 def test_other_facility_calendar_hours_are_used(self):
  from dataclasses import replace
  from practicum.replanning_validation import operating_slots
  r=self.sample();r['settings']=replace(r['settings'],weekday_open=9,weekday_close=13,weekend_open=11,weekend_close=15);slots=operating_slots(r['settings']);q=r['settings'].quantile;p=r['settings'].policy;r['coverage']=pd.DataFrame({'scenario':q,'policy':p,'block_start_dt':slots,'required_trainers':2,'scheduled_trainers':2});d=daily_profile(r,r['settings'].start);self.assertEqual(d[d.status=='Open'].minute.min(),540);self.assertEqual(d[d.status=='Open'].minute.max(),750)
 def test_holiday_closure_is_not_missing(self):
  r=self.sample();date=r['settings'].start;r['calendar_exceptions']={date:{'closed':True}};r['coverage']=r['coverage'][pd.to_datetime(r['coverage'].block_start_dt).dt.date!=pd.Timestamp(date).date()];d=daily_profile(r,date);self.assertTrue(d.status.eq('Closed').all())
 def test_timezone_conversion_respects_site(self):
  x=pd.Series(pd.to_datetime(['2026-11-02T20:00:00Z'],utc=True));self.assertEqual(local_times(x,'America/Chicago').iloc[0].hour,14);self.assertEqual(local_times(x,'America/Indiana/Indianapolis').iloc[0].hour,15)
 def test_weekly_hours_use_paid_accounting(self):
  r=self.sample();w=weekly_summary(r);self.assertEqual(len(w),4);self.assertAlmostEqual(w.modeled_paid_hours.sum(),r['weekly'].modeled_paid_hours.sum());self.assertGreater(w.modeled_paid_hours.sum(),r['coverage'].scheduled_trainers.sum()*.5)
 def test_matrix_is_numeric_and_read_only(self):
  r=self.sample();before=r['coverage'].copy(deep=True);html=matrix_html(r,r['settings'].start);self.assertIn('Closed',html);self.assertIn('30-minute',html);self.assertNotIn('worker_id',html);pd.testing.assert_frame_equal(r['coverage'],before)
 def test_heatmap_serializes_with_units_and_status(self):
  r=self.sample();spec=heatmap(r,r['settings'].start).to_dict();self.assertIn('Forecast trainers',str(spec));self.assertIn('Closed',str(spec));self.assertIn('Missing',str(spec))
 def test_financial_proxy_never_loaded_for_demo_or_other_site(self):
  for ctx in ({'location_id':'westfield','dataset_kind':'synthetic'},{'location_id':'st_louis','dataset_kind':'historical_actual'}):
   with patch('manager_finance_panel.latest_membership_proxy',side_effect=AssertionError('Unscoped historical read')):
    app=AppTest.from_string("import streamlit as st\nst.session_state['stage2_v2_run']={'location_context':"+repr(ctx)+"}\nfrom manager_finance_panel import render_membership_break_even\nrender_membership_break_even(None,416)").run();self.assertFalse(app.exception,str(app.exception));self.assertTrue(any('no historical' in x.value for x in app.caption));self.assertIsNone(app.number_input(key='sog_manual_contribution').value)
if __name__=='__main__':unittest.main()

class FrontendRefreshTests(unittest.TestCase):
 def test_refresh_excludes_engines_and_detects_changed_ui(self):
  import importlib,sys
  import frontend_runtime_v202 as loader
  loader.refresh_frontend()
  engine=sys.modules['practicum.stage2_engine'];settings=engine.Settings
  import v20_workspace
  v20_workspace._sogility_frontend_source_digest='stale-test-digest'
  with patch.object(loader.importlib,'reload',wraps=importlib.reload) as reload:
   loader.refresh_frontend();self.assertEqual([c.args[0].__name__ for c in reload.call_args_list],['v20_workspace','setup_run_component'])
  self.assertIs(engine,sys.modules['practicum.stage2_engine']);self.assertIs(settings,engine.Settings)
