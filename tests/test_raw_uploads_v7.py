
import unittest
from raw_upload_preparation_component import (
    validate_five_exports, ROLES
)

class FakeUpload:
    def __init__(self, name, data):
        self.name = name
        self.data = data

    def getvalue(self):
        return self.data


class UploadedBookingTests(unittest.TestCase):

    def example(self):
        return [
            FakeUpload(
                f"{role}__2026-09-05.csv",
                (",".join(columns) + "\n").encode()
            )
            for role, (_, columns) in ROLES.items()
        ]

    def test_valid_upload_set(self):
        snapshot, files = validate_five_exports(
            self.example()
        )
        self.assertEqual(snapshot, "2026-09-05")
        self.assertEqual(len(files), 5)

    def test_missing_file_rejected(self):
        with self.assertRaises(ValueError):
            validate_five_exports(
                self.example()[:4]
            )

    def test_different_dates_rejected(self):
        files = self.example()
        files[0].name = (
            "session_dim__2026-09-04.csv"
        )
        with self.assertRaises(ValueError):
            validate_five_exports(files)

    def test_missing_columns_rejected(self):
        files = self.example()
        files[1].data = b"wrong_column\n"
        with self.assertRaises(ValueError):
            validate_five_exports(files)

    def test_path_traversal_rejected(self):
        files = self.example()
        files[0].name = (
            "../session_dim__2026-09-05.csv"
        )
        with self.assertRaises(ValueError):
            validate_five_exports(files)
