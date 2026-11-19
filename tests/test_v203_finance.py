"""Financial arithmetic, compatibility, risk and scenario isolation."""
from copy import deepcopy
from dataclasses import replace
import unittest
from unittest.mock import patch
import pandas as pd
from practicum.stage2_engine import Settings
from practicum.replanning_validation import operating_slots
from financial_decisions_v203 import plan_totals,alternative_comparison,ComparableBaseline,baseline_comparison,evaluate_membership
from financial_ui_v203 import expense_chart_html


def formula_fixture():
    s=Settings(start='2026-11-02');slots=operating_slots(s);weekly=[];coverage=[]
    for p,total in [('Cost-efficient',874),('Peak-ready',900)]:
        for week in pd.date_range(s.start,periods=4,freq='7D'):weekly.append(dict(scenario='q90',policy=p,week_start=week,modeled_paid_hours=total/4,estimated_labor_cost_usd=total/4*16,uncovered_trainer_hours=0.))
        coverage.append(pd.DataFrame(dict(block_start_dt=slots,scenario='q90',policy=p,required_trainers=2,scheduled_trainers=2)))
    return dict(settings=s,weekly=pd.DataFrame(weekly),coverage=pd.concat(coverage,ignore_index=True),location_context={'location_id':'westfield','dataset_kind':'synthetic'})

class FinanceTests(unittest.TestCase):
 def base(self,**kw):
    fields=dict(facility='westfield',start='2026-11-02',end='2026-11-29',hourly_wage=16,confirmed_scope=True,paid_hours=900);fields.update(kw);return ComparableBaseline(**fields)
 def test_generated_policy_arithmetic_and_denominator(self):
    x=alternative_comparison(formula_fixture());self.assertEqual(x['wage_difference'],416);self.assertEqual(x['paid_hour_difference'],26);self.assertAlmostEqual(x['expense_difference_pct'],416/14400*100);self.assertEqual(x['uncovered_hour_change'],0);self.assertTrue(x['financial_advantage'])
 def test_selected_policy_changes_sign_and_denominator(self):
    r=formula_fixture();r['settings']=replace(r['settings'],policy='Peak-ready');x=alternative_comparison(r);self.assertEqual(x['wage_difference'],-416);self.assertAlmostEqual(x['expense_difference_pct'],-416/13984*100);self.assertFalse(x['financial_advantage'])
 def test_missing_policy_is_unavailable(self):
    r=formula_fixture();r['weekly']=r['weekly'][r['weekly'].policy=='Cost-efficient'];self.assertIsNone(alternative_comparison(r))
 def test_different_quantile_not_compared(self):
    r=formula_fixture();r['weekly'].loc[r['weekly'].policy=='Peak-ready','scenario']='q95';self.assertIsNone(alternative_comparison(r))
 def test_different_calendar_rejected(self):
    r=formula_fixture();r['coverage']=r['coverage'].iloc[1:]
    with self.assertRaises(ValueError):alternative_comparison(r)
 def test_lower_cost_with_worse_gap_is_not_an_advantage(self):
    r=formula_fixture();r['coverage'].loc[r['coverage'].policy=='Cost-efficient','scheduled_trainers']=1;r['weekly'].loc[r['weekly'].policy=='Cost-efficient','uncovered_trainer_hours']=42
    x=alternative_comparison(r);self.assertGreater(x['uncovered_hour_change'],0);self.assertFalse(x['financial_advantage'])
 def test_uncapped_demand_exceeding_capacity_is_visible(self):
    r=formula_fixture();r['coverage']['required_trainers']=10;r['weekly']['uncovered_trainer_hours']=336
    x=plan_totals(r);self.assertEqual(x['capacity_limited_hours'],336);self.assertEqual(x['uncovered_hours'],1344)
 def test_manager_hours_and_expense_reconcile(self):
    x=baseline_comparison(formula_fixture(),self.base());self.assertEqual(x['expense_difference'],416);self.assertEqual(x['paid_hour_difference'],26)
 def test_zero_baseline_is_not_positive_savings(self):
    x=baseline_comparison(formula_fixture(),self.base(paid_hours=0));self.assertEqual(x['expense_difference'],-13984);self.assertIsNone(x['expense_difference_pct'])
 def test_expense_only_does_not_invent_hours(self):
    x=baseline_comparison(formula_fixture(),self.base(paid_hours=None,wage_expense=12000));self.assertEqual(x['expense_difference'],-1984);self.assertIsNone(x['paid_hour_difference'])
 def test_missing_and_inconsistent_baselines_rejected(self):
    for b in [self.base(paid_hours=None),self.base(paid_hours=900,wage_expense=100),self.base(paid_hours=-1),self.base(paid_hours=float('nan'))]:
     with self.assertRaises(ValueError):baseline_comparison(formula_fixture(),b)
 def test_different_hourly_wage_is_incompatible(self):
    with self.assertRaisesRegex(ValueError,'wages differ'):baseline_comparison(formula_fixture(),self.base(hourly_wage=20))
 def test_different_period_facility_and_duties_are_incompatible(self):
    for b in [self.base(facility='st_louis'),self.base(start='2026-11-09'),self.base(end='2026-11-28'),self.base(service_scope='all_facility_payroll'),self.base(paid_definition='active_hours_only'),self.base(confirmed_scope=False)]:
     with self.assertRaises(ValueError):baseline_comparison(formula_fixture(),b)
 def test_chart_has_selected_green_comparison_gray_and_zero_baseline(self):
    html=expense_chart_html(alternative_comparison(formula_fixture()));self.assertIn('#30BE20',html);self.assertIn('#A7B2BE',html);self.assertIn('$13,984',html);self.assertIn('$14,400',html);self.assertIn('zero baseline',html);self.assertIn('width:100.000000%',html)
 def test_immutable_inputs_and_source_data(self):
    r=formula_fixture();before=r['weekly'].copy();alternative_comparison(r);baseline_comparison(r,self.base());pd.testing.assert_frame_equal(r['weekly'],before)
 def test_growth_rejects_extrapolation_without_running_model(self):
    with patch('financial_decisions_v203.growth_inputs',return_value=(None,300,350)),patch('v20_planning.generate') as generate:
     with self.assertRaises(ValueError):evaluate_membership(formula_fixture(),b'unchanged',351)
     generate.assert_not_called()
 def test_growth_is_separate_manual_scenario_not_save_or_activation(self):
    with patch('financial_decisions_v203.growth_inputs',return_value=(None,300,350)),patch('v20_planning.generate',return_value={'conditional':True}) as generate,patch('v20_planning.save_plan') as save:
     r=formula_fixture();result=evaluate_membership(r,b'unchanged',325);self.assertTrue(result['conditional']);self.assertEqual(generate.call_args.kwargs['active_members'],325);self.assertEqual(generate.call_args.kwargs['membership_basis'],'manual');save.assert_not_called();self.assertEqual(r['settings'].quantile,'q90')

class FinancialUITests(unittest.TestCase):
 def app(self):
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    import test_sequential_v101 as fixtures
    fixtures.SequentialV101Tests.setUpClass()
    a=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app/sogility_stage2_v2.py'),default_timeout=60).run();a.session_state['stage2_v2_run']=fixtures.SequentialV101Tests.old;return a.run()
 def test_overview_weekly_chart_removed_and_no_unavailable_advantage(self):
    a=self.app();self.assertFalse(a.exception);self.assertFalse(any(x.value=='Weekly staffing' for x in a.subheader));self.assertTrue(any('comparison unavailable' in x.value.lower() for x in a.caption))
 def test_baseline_requires_scope_and_uses_current_plan_numbers(self):
    from financial_ui_v203 import plan_namespace
    a=self.app();a.button(key='nav_Business Impact').click().run();prefix=plan_namespace(a.session_state['stage2_v2_run']);self.assertIsNone(a.number_input(key=prefix+'_baseline_hours').value);self.assertIsNone(a.number_input(key=prefix+'_baseline_wage').value)
    n=plan_totals(a.session_state['stage2_v2_run']);a.number_input(key=prefix+'_baseline_hours').set_value(n['paid_hours']+10).run();a.number_input(key=prefix+'_baseline_wage').set_value(n['hourly_wage']).run();self.assertFalse(any(x.label=='Potential estimated expense reduction' for x in a.metric));a.checkbox(key=prefix+'_baseline_confirm').check().run();self.assertFalse(a.exception,str(a.exception));self.assertTrue(any(x.label=='Potential estimated expense reduction' and x.value=='$160' for x in a.metric))
 def test_baseline_widgets_are_facility_and_demo_scoped(self):
    from financial_ui_v203 import plan_namespace
    r=formula_fixture();a=plan_namespace(r);r['location_context']['location_id']='st_louis';b=plan_namespace(r);r['location_context']['location_id']='westfield';r['location_context']['dataset_kind']='historical_actual';c=plan_namespace(r);self.assertEqual(len({a,b,c}),3)

 def test_capacity_warning_survives_missing_comparison_policy(self):
    from streamlit.testing.v1 import AppTest
    code="""import streamlit as st
from test_v203_finance import formula_fixture
from financial_ui_v203 import render_economics
r=formula_fixture()
r['coverage']=r['coverage'][r['coverage'].policy=='Cost-efficient'].copy()
r['coverage']['required_trainers']=10
r['weekly']=r['weekly'][r['weekly'].policy=='Cost-efficient'].copy()
r['weekly']['uncovered_trainer_hours']=336.
st.session_state['stage2_v2_run']=r
render_economics(r,lambda *args:None)
"""
    a=AppTest.from_string(code,default_timeout=60).run();self.assertFalse(a.exception,str(a.exception));self.assertTrue(any('336.0' in x.value and 'physical capacity' in x.value for x in a.warning))
