"""Optional V17 evidence never becomes a staffing or private-data dependency."""
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest

class V17PanelTests(unittest.TestCase):
    def test_aggregate_panels_and_facility_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);(r/'labor').mkdir();(r/'demand').mkdir()
            pd.DataFrame([dict(location_id='westfield',classification='provisional_training_related',records=8,source_export_paid_hours=20.,source_export_pay_amount=320.),dict(location_id='other_facility',classification='other',records=99,source_export_paid_hours=999.,source_export_pay_amount=9999.)]).to_csv(r/'labor/payroll_duty_summary.csv',index=False)
            pd.DataFrame([dict(rank=1,issue='Synthetic duty review',action='Approve definitions',status='Pending',owner='Finance')]).to_csv(r/'commercial_opportunity_register.csv',index=False)
            pd.DataFrame([dict(origin='2026-04-20',target_namespace='synthetic_rule',unit='trainer_requirement',required_trainer_hours=10.,above_capacity_intervals=0)]).to_csv(r/'demand/service_session_requirements.csv',index=False)
            info=dict(labor=dict(westfield_verified_unique_export_links=8,westfield_payroll_rows=10,westfield_training_related_associated_hours=20.),credits=dict(westfield_credit_pass_records=10,credit_pass_athletes_linking_registration_athletes=9),lifecycle_verdict='Descriptive only',assignments=dict(concurrent_assignment_hour_share=.01))
            with patch('v17_evidence_panels.latest',return_value=(r,info)):
                app=AppTest.from_string('from v17_evidence_panels import business,evidence\nbusiness()\nevidence()',default_timeout=30).run()
            self.assertFalse(app.exception,str(app.exception));self.assertEqual(app.metric[0].value,'8 / 10')
            self.assertEqual(len(app.dataframe[0].value),1);self.assertEqual(app.dataframe[0].value['records'].iloc[0],8)
            self.assertTrue(any('provisional' in x.value for x in app.info))
    def test_missing_private_findings_are_optional(self):
        with patch('v17_evidence_panels.latest',return_value=(None,None)):
            app=AppTest.from_string('from v17_evidence_panels import business,evidence\nbusiness()\nevidence()',default_timeout=30).run()
        self.assertFalse(app.exception);self.assertEqual(len(app.metric),0)

if __name__=='__main__':unittest.main()
