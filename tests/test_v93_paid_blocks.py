import unittest
import pandas as pd

from practicum.stage2_engine import assign_week, optimize_week
from practicum.stage2_availability_solver import (
    optimize_week_with_availability
)


def make(*pairs):
    return pd.DataFrame([
        dict(
            shift_start=pd.Timestamp(x),
            shift_end=pd.Timestamp(y),
            paid_hours=(
                pd.Timestamp(y) - pd.Timestamp(x)
            ).total_seconds() / 3600
        )
        for x, y in pairs
    ])


class PaidHours(unittest.TestCase):

    def test_one_shift(self):
        s, w = assign_week(make(
            ("2026-11-16 14:00", "2026-11-16 20:00")
        ))
        self.assertAlmostEqual(s.coverage_hours.sum(), 6)
        self.assertAlmostEqual(s.paid_buffer_hours.sum(), .5)
        self.assertAlmostEqual(w.total_paid_hours.sum(), 6.5)

    def test_touching_shifts_no_double_buffer(self):
        s, w = assign_week(make(
            ("2026-11-16 14:00", "2026-11-16 16:00"),
            ("2026-11-16 16:00", "2026-11-16 20:00")
        ))
        self.assertEqual(s.worker_id.nunique(), 1)
        self.assertAlmostEqual(w.total_paid_hours.sum(), 6.5)

    def test_paid_gap_continuity(self):
        s, w = assign_week(make(
            ("2026-11-16 14:00", "2026-11-16 16:00"),
            ("2026-11-16 16:30", "2026-11-16 20:00")
        ))
        self.assertEqual(s.worker_id.nunique(), 1)
        self.assertAlmostEqual(s.paid_gap_hours.sum(), .5)
        self.assertAlmostEqual(w.total_paid_hours.sum(), 6.5)

    def test_overlap_requires_two_workers(self):
        s, w = assign_week(make(*[
            ("2026-11-16 14:00", "2026-11-16 20:00")
        ] * 2))
        self.assertEqual(s.worker_id.nunique(), 2)
        self.assertAlmostEqual(w.total_paid_hours.sum(), 13)

    def test_weekly_paid_limit(self):
        s, w = assign_week(
            make(*[
                (
                    f"2026-11-{d} 14:00",
                    f"2026-11-{d} 20:00"
                )
                for d in range(16, 23)
            ]),
            max_weekly_hours=40
        )
        self.assertTrue(
            (w.total_paid_hours <= 40 + 1e-8).all()
        )
        self.assertAlmostEqual(s.paid_hours.sum(), 45.5)

    def test_solver_coverage_and_cost(self):
        t = pd.date_range(
            "2026-11-16 14:00",
            periods=12,
            freq="30min"
        )
        week = pd.DataFrame({
            "block_start_dt": t,
            "week_start": [pd.Timestamp("2026-11-16")] * 12,
            "q90_trainers": [2] * 12
        })

        for policy in ("Cost-efficient", "Peak-ready"):
            s, c = optimize_week(
                week, "q90", 8, 1., 16., policy
            )
            a, w = assign_week(s)
            self.assertEqual(
                int(c.uncovered_trainers.sum()), 0
            )
            self.assertAlmostEqual(
                w.total_paid_hours.sum(), 13
            )
            self.assertAlmostEqual(
                a.paid_hours.sum(), 13
            )

    def test_availability_buffer_hours(self):
        t = pd.date_range(
            "2026-11-16 14:00",
            periods=12,
            freq="30min"
        )
        week = pd.DataFrame({
            "block_start_dt": t,
            "week_start": [pd.Timestamp("2026-11-16")] * 12,
            "q90_trainers": [2] * 12
        })
        av = pd.DataFrame({
            "trainer_id": ["A", "B"],
            "available_start_dt": [
                pd.Timestamp("2026-11-16 13:45")
            ] * 2,
            "available_end_dt": [
                pd.Timestamp("2026-11-16 20:15")
            ] * 2
        })

        s, c, w = optimize_week_with_availability(
            week, "q90", 8, 1., 16.,
            "Cost-efficient", av
        )

        self.assertEqual(
            int(c.uncovered_trainers.sum()), 0
        )
        self.assertAlmostEqual(
            s.paid_buffer_hours.sum(), 1
        )
        self.assertAlmostEqual(
            w.total_paid_hours.sum(), 13
        )
        self.assertAlmostEqual(
            s.paid_hours.sum(), 13
        )

    def test_availability_not_long_enough(self):
        t = pd.date_range(
            "2026-11-16 14:00",
            periods=12,
            freq="30min"
        )
        week = pd.DataFrame({
            "block_start_dt": t,
            "week_start": [pd.Timestamp("2026-11-16")] * 12,
            "q90_trainers": [2] * 12
        })
        av = pd.DataFrame({
            "trainer_id": ["A", "B"],
            "available_start_dt": [
                pd.Timestamp("2026-11-16 14:00")
            ] * 2,
            "available_end_dt": [
                pd.Timestamp("2026-11-16 20:00")
            ] * 2
        })

        _, c, _ = optimize_week_with_availability(
            week, "q90", 8, 1., 16.,
            "Cost-efficient", av
        )

        self.assertGreater(
            int(c.uncovered_trainers.sum()), 0
        )
