"""V10.1 integration tests use synthetic records and the real MILP/paid-block code."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from practicum.stage2_engine import Settings, run_pipeline, read_and_validate_panel
from practicum.replanning_validation import exceptions_from_csv, operating_slots
from sequential_replanning_v101 import replan, save, load, select, validate, compatible_choices, excel


class Model:
    def fit(self, x, y): return self
    def predict(self, x): return np.full(len(x), 8.)


def history():
    times = pd.date_range('2026-06-01', '2026-10-31 23:30', freq='30min')
    return pd.DataFrame(dict(block_start_dt=times, core_registrations_load=8.,
                             active_members=200., membership_change_1m=.01,
                             membership_change_3m=.02, membership_change_6m=.03))


class SequentialV101Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = history()
        cls.settings = Settings(start='2026-10-05', capacity=3, weekday_open=14,
                                weekday_close=18, weekend_open=10, weekend_close=14,
                                compare_all_quantiles=False, compare_policies=False)
        with patch('practicum.stage2_engine.build_quantile_model', return_value=Model()):
            cls.old = run_pipeline(cls.settings, cls.frame('2026-10-05'))

    @classmethod
    def frame(cls, end):
        return cls.h[cls.h.block_start_dt < pd.Timestamp(end)].to_csv(index=False).encode()

    def update(self, old=None, end='2026-10-12', **kwargs):
        with patch('practicum.stage2_engine.build_quantile_model', return_value=Model()):
            return replan(old or self.old, self.frame(end), approved=True, **kwargs)

    def test_complete_week_required(self):
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.update(end='2026-10-06')

    def test_one_missing_interval_rejected(self):
        h = self.h[self.h.block_start_dt < pd.Timestamp('2026-10-12')]
        h = h[h.block_start_dt != pd.Timestamp('2026-10-08 15:30')]
        with self.assertRaisesRegex(ValueError, '1 elapsed operating'):
            replan(self.old, h.to_csv(index=False).encode(), approved=True)

    def test_nonfinite_demand_rejected(self):
        h=self.h[self.h.block_start_dt < pd.Timestamp('2026-10-12')].copy()
        h.loc[h.index[0],'core_registrations_load']=np.inf
        with self.assertRaisesRegex(ValueError,'nonfinite'):
            replan(self.old,h.to_csv(index=False).encode(),approved=True)

    def test_full_history_required(self):
        h = self.h[(self.h.block_start_dt >= pd.Timestamp('2026-07-01')) &
                   (self.h.block_start_dt < pd.Timestamp('2026-10-12'))]
        with self.assertRaisesRegex(ValueError, 'truncated'):
            replan(self.old, h.to_csv(index=False).encode(), approved=True)

    def test_future_data_rejected(self):
        with self.assertRaisesRegex(ValueError, 'before update Monday'):
            self.update(end='2026-10-13')

    def test_lock_and_source_immutability(self):
        before = self.old['coverage'].copy(deep=True)
        result = self.update()
        lock = pd.Timestamp('2026-10-26')
        a = before[(before.week_start >= pd.Timestamp('2026-10-12')) & (before.week_start < lock)]
        b = result['run']['coverage'];b = b[b.week_start < lock]
        self.assertEqual(a.scheduled_trainers.tolist(), b.scheduled_trainers.tolist())
        pd.testing.assert_frame_equal(before, self.old['coverage'])
        self.assertEqual(result['run']['audit']['history_validation']['missing_elapsed_slots'], 0)

    def test_locked_calendar_change_rejected(self):
        with self.assertRaisesRegex(ValueError, 'commitment window'):
            self.update(exceptions={'2026-10-13': {'closed': True}})

    def test_closure_and_half_hour_exception(self):
        rules = {'2026-10-27': {'closed': True},
                 '2026-11-02': {'open': '13:30', 'close': '17:30'}}
        result = self.update(exceptions=rules)
        cov = result['run']['coverage']
        self.assertFalse((cov.block_start_dt.dt.date == pd.Timestamp('2026-10-27').date()).any())
        self.assertIn(pd.Timestamp('2026-11-02 13:30'), set(cov.block_start_dt))
        validate(result['run'])

    def test_csv_rules_and_invalid_times(self):
        rules = exceptions_from_csv(b'date,closed,open,close\n2026-10-27,true,,\n')
        self.assertTrue(rules['2026-10-27']['closed'])
        with self.assertRaises(ValueError):
            exceptions_from_csv(b'date,closed,open,close\n2026-10-27,false,12:15,18:00\n')

    def test_compatibility_does_not_modify_legacy(self):
        old = dict(self.old, schedules=self.old['schedules'].assign(availability_status='PROVIDED_WINDOWS_OPTIMIZED'))
        choices, issues = compatible_choices(old)
        self.assertFalse(choices)
        self.assertTrue(issues)
        self.assertEqual(set(old['schedules'].availability_status), {'PROVIDED_WINDOWS_OPTIMIZED'})

    def test_save_reload_lineage_and_integrity(self):
        result = self.update(source='synthetic_parent')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); folder = save(result, root)
            loaded, hashes = load(folder, root)
            with self.assertRaisesRegex(ValueError,'already saved'):save(result,root)
            self.assertFalse(list((root/'outputs/v101_drafts').glob('.pending_*')))
            second = self.update(loaded, '2026-10-19')
            self.assertEqual(second['run']['audit']['parent_revision_id'], loaded['audit']['revision_id'])
            self.assertEqual(second['run']['audit']['parent_artifact_sha256'], hashes)
            self.assertEqual(load(folder, root)[1], hashes)
            with open(folder/'coverage.csv', 'a') as f: f.write('\n')
            with self.assertRaisesRegex(ValueError, 'integrity'):
                load(folder, root)

    def test_prior_history_cannot_silently_change_in_revision_chain(self):
        first=self.update()['run']
        h=self.h[self.h.block_start_dt < pd.Timestamp('2026-10-19')].copy()
        h.loc[h.index[0],'core_registrations_load']=100
        with self.assertRaisesRegex(ValueError,'Earlier history changed'):
            replan(first,h.to_csv(index=False).encode(),approved=True)

    def test_revised_workbook_has_interval_recommendations(self):
        result = self.update()
        wb = load_workbook(BytesIO(excel(result)), read_only=True, data_only=True)
        self.assertEqual(wb.sheetnames[0], 'Headcount by interval')
        self.assertEqual(wb.worksheets[0].max_row-1, len(result['run']['coverage']))
        wb.close()


if __name__ == '__main__': unittest.main()
