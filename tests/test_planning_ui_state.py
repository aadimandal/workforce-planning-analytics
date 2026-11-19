import datetime as dt
import unittest

from planning_ui_state import (
    restore_form, remember_form,
    on_upload_change, effective_upload_bytes,
    retained_upload_name
)

class FakeUpload:
    name = "sample.csv"

    def getvalue(self):
        return b"example,values\n1,2\n"

class PlanningStateTests(unittest.TestCase):

    def test_settings_survive_navigation(self):
        state = {}
        restore_form(state, dt.date(2026, 11, 16))
        state["v2_q"] = "q95"
        state["v2_wage"] = 22.0
        state["v2_start"] = dt.date(2026, 11, 23)
        remember_form(state)

        for key in ["v2_q", "v2_wage", "v2_start"]:
            state.pop(key)

        restore_form(state, dt.date(2026, 12, 7))

        self.assertEqual(state["v2_q"], "q95")
        self.assertEqual(state["v2_wage"], 22.0)
        self.assertEqual(
            state["v2_start"],
            dt.date(2026, 11, 23)
        )

    def test_file_retention_and_clearing(self):
        state = {"v2_frame": FakeUpload()}

        raw = effective_upload_bytes(
            state, "v2_frame", state["v2_frame"]
        )

        self.assertEqual(
            raw, b"example,values\n1,2\n"
        )

        state.pop("v2_frame")

        self.assertEqual(
            retained_upload_name(
                state, "v2_frame", None
            ),
            "sample.csv"
        )

        self.assertEqual(
            effective_upload_bytes(
                state, "v2_frame", None
            ),
            raw
        )

        state["v2_frame"] = None
        on_upload_change(state, "v2_frame")

        self.assertIsNone(
            effective_upload_bytes(
                state, "v2_frame", None
            )
        )

    def test_completed_run_is_unchanged(self):
        state = {
            "stage2_v2_run": {
                "settings": "completed"
            }
        }

        restore_form(state, dt.date(2026, 11, 16))
        remember_form(state)

        self.assertEqual(
            state["stage2_v2_run"],
            {"settings": "completed"}
        )
