from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import pandas as pd


class HistoricalBaselineCLI(unittest.TestCase):
    def test_synthetic_labor_and_financial_exports(self):
        script = Path(__file__).resolve().parents[1] / 'src' / 'baseline_pipeline.py'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'shifts_tasked_fixture.csv').write_text(
                'Customer ID,Staff ID,Staff Type,Role,Task,Date,Start Time,End Time,Shift Duration,Hourly Rate,Amount Earned\n'
                '1,101,Staff,Trainer,Training,2026-08-03,14:00,16:00,2,20,40\n')
            (root / 'payroll_monthly_fixture.csv').write_text(
                'Customer ID,Month,Hourly Amount Earned,Session Amount Earned,Total Amount Earned\n1,2026-08-01,40,0,40\n')
            (root / 'revenue_fixture.csv').write_text('Customer ID,Date,Amount\n1,2026-08-03,100\n')
            output = root / 'output'
            process = subprocess.run([sys.executable, str(script), '--data-dir', folder, '--location-customer-id', '1',
                '--window-start','2026-08-03','--window-end','2026-08-03','--as-of','2026-09-01','--out', str(output)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(process.returncode, 0, process.stderr)
            metrics = pd.read_csv(output / 'baseline_results_long.csv').set_index('metric')['value']
            self.assertEqual(metrics['trainer_paid_hours'], 2)
            self.assertEqual(metrics['labor_cost_actual_rates'], 40)
            self.assertAlmostEqual(metrics['trailing_payroll_pct_net_revenue'], .4)
