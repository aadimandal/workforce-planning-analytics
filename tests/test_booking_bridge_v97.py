"""Synthetic negative/positive prerequisite checks; never reads client records."""
from pathlib import Path
import tempfile
import unittest
import pandas as pd
from practicum.booking_bridge_v97 import evaluate_inputs

class BookingBridgeChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        p=self.root/'data/interim/integration'
        p.mkdir(parents=True)
        self.session=self.root/'slots.csv'
        pd.DataFrame({
            'block_start_dt':['2025-01-15 14:00:00','2025-02-01 14:00:00'],
            'slot_date':['2025-01-15','2025-02-01'],
            'core_registrations_load':[1,2],
        }).to_csv(self.session,index=False)
        self.mem=p/'monthly_membership_demand_panel.csv'
        self.staff=p/'westfield_provisional_staffed_slot_calendar_2025_2026.csv'
        pd.DataFrame({
            'location':['Westfield','Westfield'],
            'month':['2025-01-01','2025-02-01'],
            'active_members':[100,102],
            'membership_change_1m':[.0,.02],
            'membership_change_3m':[.0,.02],
            'membership_change_6m':[.0,.02],
        }).to_csv(self.mem,index=False)
        pd.DataFrame({
            'shift_date':['2025-01-15','2025-02-01'],
            'hour':[14,14], 'minute':[0,0],
            'all_shift_capacity':[2,2],
            'staff_only_capacity':[2,2],
        }).to_csv(self.staff,index=False)
    def test_complete_prerequisites(self):
        issues,_=evaluate_inputs(self.root,self.session,'2025-02-01',start='2025-01-01')
        self.assertEqual(issues,[])
    def test_missing_month_blocked(self):
        df=pd.read_csv(self.mem).iloc[:1]
        df.to_csv(self.mem,index=False)
        issues,_=evaluate_inputs(self.root,self.session,'2025-02-01',start='2025-01-01')
        self.assertIn('2025-02', '\n'.join(issues))
    def test_outdated_staffing_blocked(self):
        df=pd.read_csv(self.staff).iloc[:1]
        df.to_csv(self.staff,index=False)
        issues,_=evaluate_inputs(self.root,self.session,'2025-02-01',start='2025-01-01')
        self.assertIn('Staffing evidence ends','\n'.join(issues))
    def test_duplicate_history_rejected(self):
        df=pd.read_csv(self.session)
        pd.concat([df,df.iloc[[0]]],ignore_index=True).to_csv(self.session,index=False)
        with self.assertRaisesRegex(ValueError,'duplicate'):
            evaluate_inputs(self.root,self.session,'2025-02-01',start='2025-01-01')
    def test_future_history_rejected(self):
        with self.assertRaisesRegex(ValueError,'current or future'):
            evaluate_inputs(self.root,self.session,'2999-01-01',start='2025-01-01')

if __name__=='__main__': unittest.main()
