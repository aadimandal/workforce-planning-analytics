
import unittest
from financial_context_v9 import (
    validate_financial_uploads,
    summarize_financial,
    FILES
)

class Upload:
    def __init__(self, name, raw):
        self.name = name
        self.raw = raw

    def getvalue(self):
        return self.raw

def samples():
    data = {
        "revenue_fact.csv":
            b"Revenue ID,Customer ID,Date ID,Time ID,"
            b"Total Without Tax,Refund ID\n"
            b"1,100,1,1,100,\n"
            b"2,100,2,1,-20,77\n"
            b"3,200,1,1,50,\n",
        "hourly_pay_details.csv":
            b"Customer ID,Business,Date,Amount Earned\n"
            b'100,"Sogility - Westfield, IN",'
            b"2026-09-01,60\n",
        "membership_revenue.csv":
            b"Customer ID,Business,Date,Revenue\n"
            b'100,"Sogility - Westfield, IN",'
            b"2026-09-01,80\n"
    }

    return [
        Upload(name, value)
        for name, value in data.items()
    ]

class FinanceTests(unittest.TestCase):
    def test_three_files(self):
        self.assertEqual(
            set(validate_financial_uploads(samples())),
            set(FILES)
        )

    def test_optional(self):
        self.assertIsNone(
            validate_financial_uploads([])
        )

    def test_missing_file(self):
        with self.assertRaises(ValueError):
            validate_financial_uploads(samples()[:2])

    def test_missing_columns(self):
        files = samples()
        files[0].raw = b"wrong_column\n"

        with self.assertRaises(ValueError):
            validate_financial_uploads(files)

    def test_westfield_only(self):
        files = validate_financial_uploads(
            samples()
        )

        dates = (
            b"Date ID,Full Date\n"
            b"1,2026-09-01\n"
            b"2,2026-10-02\n"
        )

        report = summarize_financial(
            files, dates, "2026-09-04"
        )

        self.assertEqual(
            report["transaction_rows"], 2
        )

        self.assertEqual(
            report["negative_transaction_rows"], 1
        )

        self.assertEqual(
            report[
                "transaction_rows_after_booking_cutoff"
            ], 1
        )

        self.assertFalse(
            report["profit_validated"]
        )
