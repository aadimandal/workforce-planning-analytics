"""Application integration and preservation guards; synthetic data only."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
import sequential_replanning_v101 as sequential
from practicum.stage2_engine import save_run
import test_sequential_v101 as fixtures

ROOT=Path(__file__).resolve().parents[1]
ENGINE_HASHES={"stage2_engine.py":"85418700f9283a38edbca9965c5898d34166e7aa44108168ef05c52dae71c6fb","stage2_availability_solver.py":"59825da7cd7c5779e5166086bc668f004f97796869d4e4b3ed773e5566b1aa1b","backtest_athlete_load.py":"c32f3cb36969e75141594932c197acdecc6402b6280dd2cc5c901b00aace5fa6","backtest_athlete_quantile_load.py":"94bb306ac0e043f4d0c2fd287645849cadc2faf2f68dd3cfe96181218d09656a"}
COMPARE_HASH='8a69c0b15083705ce2a0eedc515ecebee551e59b290c416b035f2c3fb54d79aa'


class Upload:
    def __init__(self,raw):self.raw=raw
    def getvalue(self):return self.raw


class PlatformAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SequentialV101Tests.setUpClass()
        cls.sample_run=fixtures.SequentialV101Tests.old

    def test_validated_engines_and_compare_plans_unchanged(self):
        for name,digest in ENGINE_HASHES.items():
            self.assertEqual(hashlib.sha256((ROOT/'src/practicum'/name).read_bytes()).hexdigest(),digest)
        text=(ROOT/'app/sogility_stage2_v2.py').read_text()
        compare=text.split('def render_legacy_comparison(run):')[1].split('# END_LEGACY_COMPARISON')[0]
        self.assertEqual(hashlib.sha256(compare.encode()).hexdigest(),COMPARE_HASH)

    def test_navigation_and_headcount_views(self):
        app=AppTest.from_file(str(ROOT/'app/sogility_stage2_v2.py'),default_timeout=30).run()
        self.assertFalse(app.exception)
        app.session_state['stage2_v2_run']=self.sample_run
        for page in ['Overview','Schedule Calendar','Business Impact','Setup & Run','Booking Review']:
            app.button(key='nav_'+page).click().run()
            self.assertFalse(app.exception,str(app.exception))
            if page=='Overview':self.assertTrue(any('Peak recommended' in m.label for m in app.metric))

    def test_component_upload_generate_export_save_reload_and_next_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch('practicum.stage2_engine.RUNS',root/'outputs/stage2_runs'):
                source=save_run(self.sample_run)
            orig_plans,orig_load,orig_save=sequential.plans,sequential.load,sequential.save
            before=orig_load(source,root)[1]
            upload={'raw':fixtures.SequentialV101Tests.frame('2026-10-12')}
            def uploader(label,*args,**kwargs):
                return Upload(upload['raw']) if kwargs.get('key')=='v101_frame' else None
            with patch.object(sequential,'plans',side_effect=lambda *_:orig_plans(root)), \
                 patch.object(sequential,'load',side_effect=lambda folder,*_:orig_load(folder,root)), \
                 patch.object(sequential,'save',side_effect=lambda result:orig_save(result,root)), \
                 patch('streamlit.file_uploader',side_effect=uploader), \
                 patch('practicum.stage2_engine.build_quantile_model',return_value=fixtures.Model()):
                app=AppTest.from_string('from sequential_replanning_v101 import render\nrender()',default_timeout=30).run()
                app.checkbox[0].check().run()
                app.button(key='v101_run').click().run()
                self.assertFalse(app.exception,str(app.exception));self.assertFalse(app.error)
                self.assertTrue(app.get('download_button'))
                result=app.session_state['v101_result'][1]
                self.assertEqual(result['decision'],'2026-10-12')
                app.button(key='v101_save').click().run()
                self.assertFalse(app.error)
                drafts=[p for p in orig_plans(root) if p!=source]
                self.assertEqual(len(drafts),1)
                saved=orig_load(drafts[0],root)[0]
                app.run()  # Refresh saved-plan options after publishing the draft.
                upload['raw']=fixtures.SequentialV101Tests.frame('2026-10-19')
                app.selectbox(key='v101_folder').set_value(drafts[0]).run()
                app.checkbox[0].check().run()
                app.button(key='v101_run').click().run()
                self.assertFalse(app.exception,str(app.exception));self.assertFalse(app.error)
                second=app.session_state['v101_result'][1]
                self.assertEqual(second['decision'],'2026-10-19')
                self.assertEqual(second['run']['audit']['parent_revision_id'],saved['audit']['revision_id'])
                self.assertEqual(orig_load(source,root)[1],before)


if __name__=='__main__':unittest.main()
