"""Compare calendar forecasts and issue-time booking signals on fresh synthetic appointment peaks."""

from argparse import ArgumentParser
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import perf_counter
import json
import platform

import numpy as np
import pandas as pd
from scipy import __version__ as scipy_version

from examples.benchmark_forecast_calibration import checksum, residual_bounds
from staffing_optimizer import ShiftConstraints, optimize


START = pd.Timestamp("2026-08-03")
SELECTION_START, CALIBRATION_START, HOLDOUT_START, END = (56, 70, 98, 126)
SPLITS = ("training", "selection", "calibration", "holdout")
BUDGETS_CENTS = (36000, 54000, 72000)
WAGE_CENTS = 2400
UNITS_PER_WORKER = 5
EXPOSURE = ["location_id", "bucket_start", "issue_time", "weekday", "slot", "known_bookings"]
POLICIES = ("calendar", "calendar_plus_bookings")
RECONCILE_KEYS = ["location_id", "bucket_start"]


@dataclass(frozen=True)
class Case:
    name: str
    seed: int
    notice_shift: bool


CASES = (Case("advance_a", 77839, False), Case("advance_b", 76187, False),
         Case("short_notice_a", 79619, True), Case("short_notice_b", 70919, True))


def generate(case):
    """Make snapshots by timestamp, then keep actual arrivals on an outcome ledger."""
    rng = np.random.Generator(np.random.PCG64(case.seed))
    rows, events = [], []
    for day in range(END):
        date = START + pd.Timedelta(days=day)
        weekday = date.day_of_week
        if weekday >= 5:
            continue
        issue = date.normalize() - pd.Timedelta(days=weekday + 1) + pd.Timedelta(hours=17)
        for slot in range(6):
            opening = date + pd.Timedelta(hours=8, minutes=30 * slot)
            shifted = case.notice_shift and day >= HOLDOUT_START
            regular = rng.poisson((1.1, 1.8, 2.4, 1.9, 1.6, 0.8)[slot] + .22 * weekday)
            group_probability = .135 + (.19 if shifted and slot >= 3 else 0)
            grouped = 6 + rng.poisson(7) if rng.random() < group_probability else 0
            extra = rng.poisson(.45)  # Unbooked walk-ins are never a booking signal.
            arrives = extra
            for group, count in ((False, regular), (True, grouped)):
                p_known = (.09 if shifted else .88) if group else .78
                p_known -= .035 * weekday
                for _ in range(count):
                    if rng.random() < max(.02, p_known):
                        booked_at = issue - pd.Timedelta(minutes=int(rng.integers(1, 6 * 24 * 60)))
                    else:
                        room = int((opening - issue) / pd.Timedelta(minutes=1)) - 15
                        booked_at = issue + pd.Timedelta(minutes=int(rng.integers(1, room)))
                    attended = int(rng.random() < (.9 if group else .82))
                    arrives += attended
                    events.append((opening, issue, booked_at, attended, group))
            rows.append((case.name, opening, issue, weekday, slot, arrives, extra, grouped))
    grid = pd.DataFrame(rows, columns=[*EXPOSURE[:-1], "actual_arrivals", "walk_ins", "group_booked"])
    ledger = pd.DataFrame(events, columns=["bucket_start", "issue_time", "booked_at", "attended", "group"])
    early = ledger[ledger["booked_at"].le(ledger["issue_time"])]
    counts = early.groupby("bucket_start").size()
    group_counts = early.loc[early["group"]].groupby("bucket_start").size()
    grid["known_bookings"] = grid["bucket_start"].map(counts).fillna(0).astype(int)
    grid["known_group_bookings"] = grid["bucket_start"].map(group_counts).fillna(0).astype(int)
    return grid, ledger


def split(frame):
    offset = (frame["bucket_start"].dt.normalize() - START).dt.days
    borders = (0, SELECTION_START, CALIBRATION_START, HOLDOUT_START, END)
    return {name: frame[offset.ge(first) & offset.lt(last)].reset_index(drop=True)
            for name, first, last in zip(SPLITS, borders, borders[1:])}


def freeze(inputs):
    return {
        "source_sha256": sha256(Path(__file__).read_bytes()).hexdigest(), "start": START.date().isoformat(),
        "split_offsets_days": [0, SELECTION_START, CALIBRATION_START, HOLDOUT_START, END],
        "budgets_cents_per_week": list(BUDGETS_CENTS), "wage_cents_per_hour": WAGE_CENTS,
        "units_per_worker": UNITS_PER_WORKER, "policy_names": list(POLICIES),
        "fixtures": {case.name: {"seed": case.seed, "short_notice_shift": case.notice_shift,
           "outcomes_and_snapshot": {name: checksum(frame) for name, frame in split(grid).items()},
           "booking_ledger": {name: checksum(frame) for name, frame in split(ledger).items()}}
           for case, (grid, ledger) in inputs.items()},
    }


def season_table(training):
    return training.groupby(["weekday", "slot"])[["actual_arrivals", "known_bookings"]].median().rename(
        columns={"actual_arrivals": "calendar_arrivals", "known_bookings": "calendar_bookings"})


def point_forecasts(covariates, norms, coefficient):
    if list(covariates.columns) != EXPOSURE:
        raise ValueError("Pass only fields knowable at forecast issue time.")
    fitted = covariates.join(norms, on=["weekday", "slot"], validate="many_to_one")
    calendar = fitted["calendar_arrivals"]
    booking = (calendar + coefficient * (fitted["known_bookings"] - fitted["calendar_bookings"])).clip(lower=0)
    return dict(zip(POLICIES, (calendar.to_numpy(), booking.to_numpy())))


def fit(slices):
    """Learn from completed historical rows. Only issue-time fields reach prediction."""
    fitting = {name: slices[name] for name in SPLITS[:-1]}
    if any(table["bucket_start"].ge(START + pd.Timedelta(days=HOLDOUT_START)).any()
           for table in fitting.values()):
        raise ValueError("Training, selection and calibration must precede the holdout.")
    training, selection, calibration = [fitting[name] for name in SPLITS[:-1]]
    norms = season_table(training)
    within = training.join(norms, on=["weekday", "slot"], validate="many_to_one")
    change = within["known_bookings"] - within["calendar_bookings"]
    rate = float((change * (within["actual_arrivals"] - within["calendar_arrivals"])).sum() / max(1, change.pow(2).sum()))
    rate = min(2.0, max(0.0, rate))
    selection_errors = {multiplier: float(np.abs(selection["actual_arrivals"].to_numpy() -
        point_forecasts(selection[EXPOSURE], norms, multiplier * rate)[POLICIES[1]]).mean())
        for multiplier in (.65, 1.0)}
    coefficient = rate * min(selection_errors, key=lambda value: (selection_errors[value], value))
    calibrated = point_forecasts(calibration[EXPOSURE], norms, coefficient)
    bounds = {name: residual_bounds(pd.DataFrame({"residual": calibration["actual_arrivals"] - predictions}), "pooled")
              for name, predictions in calibrated.items()}
    past = pd.concat(fitting.values())["actual_arrivals"]
    peak = int(np.ceil(np.quantile(past[past.gt(0)], .85)))
    return norms, coefficient, bounds, {"coefficient": coefficient, "unshrunk_coefficient": rate,
        "selection_mae_by_multiplier": selection_errors, "residual_adjustments_q10_q90": bounds, "peak_threshold": peak}


def schedules(predictions, cap):
    rostered = []
    for _, week in predictions.groupby("issue_time"):
        required = np.ceil(week["q90"] / UNITS_PER_WORKER).astype(int)
        requirements = week[RECONCILE_KEYS].assign(role_id="coach", required_headcount=required,
                     maximum_headcount=8, shortage_weight=1, hourly_cost=WAGE_CENTS / 100)
        result = optimize(requirements, ShiftConstraints(30, 1, 3, 30), budget_cents=cap, require_full_coverage=False)
        shifts = result["shifts"]
        wages_ticks = sum(int(((item.shift_end - item.shift_start) // pd.Timedelta(minutes=1)) * item.headcount)
                          * WAGE_CENTS for item in shifts.itertuples(index=False))
        if wages_ticks != result["budget"]["total_wage_cent_minutes"] or wages_ticks > cap * 60:
            raise AssertionError("Independently calculated paid wages disagree with the hard cap or ledger.")
        if result["solver_status"] != "optimal":
            raise AssertionError("A wage comparison requires proved optimality.")
        rostered.append((result["coverage"][RECONCILE_KEYS + ["scheduled_headcount"]], wages_ticks))
    staffed = pd.concat([table for table, _ in rostered], ignore_index=True)
    return staffed, [wages for _, wages in rostered]


def score(case, generated):
    slices = split(generated)
    norms, coefficient, bounds, provenance = fit(slices)
    final = slices["holdout"]
    future = final[EXPOSURE]
    forecast = point_forecasts(future, norms, coefficient)
    result, detail = {}, []
    actual = final["actual_arrivals"]
    peak = actual.ge(provenance["peak_threshold"])
    for label, point in forecast.items():
        low, high = bounds[label]
        predicted = future.assign(point=point, q10=np.maximum(0, point + low), q90=np.maximum(0, point + high))
        covered = actual.le(predicted["q90"])
        error = actual - point
        upper_error = actual - predicted["q90"]
        costs = {}
        for cap in BUDGETS_CENTS:
            staff, weekly_costs = schedules(predicted, cap)
            realized = final.merge(predicted[[*RECONCILE_KEYS, "point", "q10", "q90"]], on=RECONCILE_KEYS,
                                   validate="one_to_one").merge(staff, on=RECONCILE_KEYS, validate="one_to_one")
            shortage = (np.ceil(realized["actual_arrivals"] / UNITS_PER_WORKER) - realized["scheduled_headcount"]).clip(lower=0)
            detail.append(realized.assign(policy=label, cap_cents_per_week=cap, is_peak=peak, actual_shortage=shortage))
            costs[str(cap)] = {"wages": sum(weekly_costs) / 6000,
                              "weekly_wage_cent_minutes": weekly_costs,
                              "uncovered_worker_intervals": int(shortage.sum()),
                              "peak_uncovered_worker_intervals": int(shortage[peak].sum())}
        result[label] = {"mae": float(np.abs(error).mean()), "rmse": float(np.sqrt(np.square(error).mean())),
                         "wape": float(np.abs(error).sum() / actual.sum()), "covered": int(covered.sum()),
                         "peaks_covered": int((covered & peak).sum()),
                         "pinball_90": float(np.maximum(.9 * upper_error, -.1 * upper_error).mean()),
                         "width_q10_q90": float((predicted["q90"] - predicted["q10"]).mean()), "staffing": costs}
    early, late = generated[generated["bucket_start"].lt(final["bucket_start"].min())], final
    return {"name": case.name, "intervals": len(final), "peaks": int(peak.sum()),
            "group_booking_known_share": {name: float(rows["known_group_bookings"].sum() / rows["group_booked"].sum())
                for name, rows in (("before_holdout", early), ("holdout", late))},
            "fit": provenance, "policies": result}, pd.concat(detail, ignore_index=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--freeze", action="store_true")
    option.add_argument("--out", type=Path)
    args = parser.parse_args()
    fixtures = {case: generate(case) for case in CASES}
    current = freeze(fixtures)
    if args.freeze:
        args.manifest.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
        return
    if json.loads(args.manifest.read_text(encoding="utf-8")) != current:
        raise SystemExit("The experiment or immutable fixture fingerprints differ from the pre-score freeze.")
    args.out.mkdir(parents=True, exist_ok=True)
    reports = []
    for case, (generated, _) in fixtures.items():
        start = perf_counter()
        report, detail = score(case, generated)
        report["case_runtime_seconds"] = round(perf_counter() - start, 6)
        detail.to_csv(args.out / f"{case.name}-intervals.csv", index=False)
        reports.append(report)
    output = {"runtime": {"python": platform.python_version(), "platform": platform.platform(), "numpy": np.__version__,
                          "pandas": pd.__version__, "scipy": scipy_version}, "cases": reports}
    (args.out / "booking-peaks.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    for report in reports:
        print(report["name"], report["intervals"], report["peaks"],
              [(name, value["covered"], value["peaks_covered"], value["staffing"]["54000"]["uncovered_worker_intervals"])
               for name, value in report["policies"].items()])


if __name__ == "__main__":
    main()
