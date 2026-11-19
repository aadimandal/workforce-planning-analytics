"""Direct provider upload -> all alternatives -> seven pages -> Excel."""
import datetime as dt
from io import BytesIO
from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from openpyxl import load_workbook
from practicum.stage2_engine import Settings
from practicum.provider_contract import provider_fixture
from test_provider_contract import history
from test_setup_v4 import DummyModel
from manager_plan_export import manager_excel_bytes,available_choices

ROOT=Path(__file__).resolve().parents[1]
class Upload:
    name='sogility_operating_history.csv'
    def __init__(self,raw):self.raw=raw
    def getvalue(self):return self.raw

class V14ApplicationTests(unittest.TestCase):
    def test_direct_upload_generate_all_six_and_headcount_excel(self):
        s=Settings(start='2026-11-02');f=provider_fixture(history(),s,cutoff='2026-11-02T00:00:00-05:00',kind='historical_actual')
        raw=f.to_csv(index=False).encode()
        def uploader(*args,**kwargs):return Upload(raw) if kwargs.get('key')=='v20_live_westfield_file' else None
        with tempfile.TemporaryDirectory() as tmp,patch('streamlit.file_uploader',side_effect=uploader),patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()),patch('v20_planning.save_plan',return_value=Path(tmp)/'separate_saved_test_plan'):
            app=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=60).run()
            app.button(key='nav_'+'Setup & Run').click().run()
            app.date_input(key='v20_live_westfield_start').set_value(dt.date(2026,11,2)).run()
            app.button(key='v4_generate').click().run()
            self.assertFalse(app.exception,str(app.exception));self.assertFalse(app.error,[x.value for x in app.error])
            run=app.session_state['stage2_v2_run'];self.assertEqual(len(available_choices(run)),6)
            self.assertEqual(run['location_context']['input_kind'],'provider_csv');self.assertEqual(run['location_context']['dataset_kind'],'historical_actual')
            self.assertFalse(any('SYNTHETIC' in w for w in run['warnings']))
            for q,policy in available_choices(run):
                b=manager_excel_bytes(run,q,policy);wb=load_workbook(BytesIO(b),data_only=True,read_only=True)
                self.assertEqual(wb.sheetnames[0],'Headcount by interval')
                self.assertEqual(wb.worksheets[0].cell(2,6).value,'Proposed')
                self.assertNotEqual(wb['Start Here']['A17'].value,'SYNTHETIC DEMONSTRATION')
                head=run['coverage'][(run['coverage'].scenario==q)&(run['coverage'].policy==policy)]
                self.assertEqual(wb.worksheets[0].max_row-1,len(head));self.assertEqual(sum(row[1] for row in wb.worksheets[0].iter_rows(min_row=2,values_only=True)),head.scheduled_trainers.sum());wb.close()
            for page in ['Overview','Booking Review','Setup & Run','Schedule Calendar','Business Impact','Overview']:
                app.button(key='nav_'+page).click().run();self.assertFalse(app.exception,str(app.exception))
    def test_conditional_retention_controls_recalculate(self):
        app=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=40).run();app.button(key='nav_'+'Business Impact').click().run()
        self.assertTrue(any(x.key=='v14_intervention' for x in app.number_input),'Conditional inputs must remain available without private research files.')
        app.number_input(key='v14_intervention').set_value(700.).run()
        self.assertFalse(app.exception)
        self.assertTrue(any(m.label=='Conditional net benefit' and m.value=='$500.00' for m in app.metric))

if __name__=='__main__':unittest.main()
