"""Manager workbook context and daily total checks; no private data."""
from datetime import datetime
from contextlib import closing
from io import BytesIO
import unittest
from openpyxl import load_workbook
import test_sequential_v101 as fixtures
from manager_plan_export import manager_excel_bytes
from manager_download_preview import extract_workbook_preview

class V20ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SequentialV101Tests.setUpClass()
        cls.sample=fixtures.SequentialV101Tests.old
    def book(self):
        context=dict(location_id='westfield',facility_name='Westfield',timezone='America/Indiana/Indianapolis',dataset_kind='synthetic',effective_membership=dict(basis='manual',count=321,source_month='2026-09-01'))
        return manager_excel_bytes(dict(self.sample,location_context=context),'q90','Cost-efficient')
    def test_applied_membership_and_scope_are_visible(self):
        with closing(load_workbook(BytesIO(self.book()),read_only=True,data_only=True)) as wb:
            self.assertEqual(wb.sheetnames[0],'Headcount by interval')
            self.assertEqual(wb['Start Here']['C23'].value,'Westfield')
            self.assertEqual(wb['Start Here']['C24'].value,'America/Indiana/Indianapolis')
            self.assertEqual(wb['Start Here']['C25'].value,'Current membership count')
            self.assertEqual(wb['Start Here']['C26'].value,321)
            self.assertEqual(wb['Start Here']['A17'].value,'SYNTHETIC DEMONSTRATION')
    def test_daily_paid_hours_and_cost_equal_weekly_totals(self):
        with closing(load_workbook(BytesIO(self.book()),read_only=True,data_only=True)) as wb:
            days=[row for row in wb['Review Notes'].iter_rows(values_only=True) if isinstance(row[0],datetime)]
            self.assertEqual(len(days),28)
            self.assertAlmostEqual(sum(row[2] for row in days),float(self.sample['weekly'].modeled_paid_hours.sum()))
            self.assertAlmostEqual(sum(row[3] for row in days),float(self.sample['weekly'].estimated_labor_cost_usd.sum()))
    def test_existing_preview_contract_still_reconciles(self):
        view=extract_workbook_preview(self.book())
        self.assertEqual(view['coverage_rows'],len(self.sample['coverage']))
        self.assertAlmostEqual(view['cost'],float(self.sample['weekly'].estimated_labor_cost_usd.sum()))
    def test_missing_legacy_count_is_unavailable_not_zero(self):
        with closing(load_workbook(BytesIO(manager_excel_bytes(self.sample,'q90','Cost-efficient')),read_only=True,data_only=True)) as wb:
            self.assertEqual(wb['Start Here']['C26'].value,'Not recorded in this saved plan')

if __name__=='__main__':unittest.main()
