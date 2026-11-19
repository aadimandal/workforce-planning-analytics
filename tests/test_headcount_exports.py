from io import BytesIO
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

import test_sequential_v101 as fixtures
from manager_plan_export import manager_excel_bytes
from manager_download_preview import extract_workbook_preview


class HeadcountExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SequentialV101Tests.setUpClass()
        cls.sample_run=fixtures.SequentialV101Tests.old

    def test_headcount_first_and_branded(self):
        payload=manager_excel_bytes(self.sample_run,'q90','Cost-efficient')
        wb=load_workbook(BytesIO(payload),data_only=True)
        self.assertEqual(wb.sheetnames[0],'Headcount by interval')
        ws=wb.worksheets[0]
        self.assertEqual(ws['A1'].fill.fgColor.rgb,'0030BE20')
        self.assertEqual(ws['A1'].font.color.rgb,'00000000')
        self.assertEqual(ws.max_row-1,len(self.sample_run['coverage']))
        self.assertIn('Trainer Shifts',wb.sheetnames)
        view=extract_workbook_preview(payload)
        self.assertEqual(view['coverage_rows'],len(self.sample_run['coverage']))
        wb.close()

    def test_legacy_workbook_preview_still_supported(self):
        wb=load_workbook(BytesIO(manager_excel_bytes(self.sample_run,'q90','Cost-efficient')))
        del wb['Headcount by interval']
        payload=BytesIO();wb.save(payload);wb.close()
        view=extract_workbook_preview(payload.getvalue())
        self.assertTrue(view['headcount'].empty)

    def test_mismatched_headcount_rejected(self):
        wb=load_workbook(BytesIO(manager_excel_bytes(self.sample_run,'q90','Cost-efficient')))
        wb['Headcount by interval']['B2']=99
        payload=BytesIO();wb.save(payload);wb.close()
        with self.assertRaisesRegex(ValueError,'disagree'):extract_workbook_preview(payload.getvalue())


if __name__=='__main__':unittest.main()
