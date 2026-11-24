"""Write a manager-readable staffing schedule workbook from plan outputs."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


ROLE_FILLS = ["D9EAF7", "E2F0D9", "FCE4D6", "E4DFEC", "FFF2CC", "DDEBF7"]
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
SUMMARY_FILL = PatternFill("solid", fgColor="D9EAF7")


def _shift_slots(shifts: pd.DataFrame, location_id: str, day: pd.Timestamp) -> list[dict]:
    slots = []
    subset = shifts[(shifts["location_id"].eq(location_id)) &
                    (shifts["coverage_start"].dt.normalize().eq(day))]
    counts: dict[str, int] = defaultdict(int)
    for shift in subset.sort_values(["coverage_start", "role_id"]).itertuples(index=False):
        for _ in range(int(shift.headcount)):
            counts[shift.role_id] += 1
            slots.append({"role_id": shift.role_id, "label": f"{shift.role_id} {counts[shift.role_id]}",
                          "start": shift.coverage_start, "end": shift.coverage_end})
    return slots


def write_schedule_workbook(path: Path, forecast: pd.DataFrame, coverage: pd.DataFrame,
                            shifts: pd.DataFrame) -> None:
    """Create weekly tabs with vertically stacked day/location shift grids."""
    forecast, coverage, shifts = forecast.copy(), coverage.copy(), shifts.copy()
    for frame, columns in ((forecast, ["bucket_start"]), (coverage, ["bucket_start"]),
                           (shifts, ["shift_start", "shift_end"])):
        for column in columns:
            frame[column] = pd.to_datetime(frame[column])
    for column, fallback in (("coverage_start", "shift_start"), ("coverage_end", "shift_end")):
        shifts[column] = pd.to_datetime(shifts[column] if column in shifts else shifts[fallback])
    workbook = Workbook()
    workbook.remove(workbook.active)
    role_colors: dict[str, str] = {}
    slot_lookup = {
        (location_id, pd.Timestamp(day)): _shift_slots(shifts, location_id, pd.Timestamp(day))
        for location_id, day in coverage.assign(day=coverage["bucket_start"].dt.normalize())[["location_id", "day"]]
        .drop_duplicates().itertuples(index=False, name=None)
    }
    max_worker_slots = max((len(slots) for slots in slot_lookup.values()), default=0)
    # Keep planning metrics aligned when different days need different staff counts.
    summary_start = max_worker_slots + 3
    title_end = summary_start + 3
    for week in sorted(coverage["bucket_start"].dt.to_period("W-SUN").unique()):
        worksheet = workbook.create_sheet(f"Week of {week.start_time:%Y-%m-%d}")
        worksheet.sheet_view.showGridLines = False
        worksheet.freeze_panes = "A3"
        row = 1
        week_coverage = coverage[coverage["bucket_start"].dt.to_period("W-SUN").eq(week)]
        for day in sorted(week_coverage["bucket_start"].dt.normalize().unique()):
            for location_id in sorted(week_coverage[week_coverage["bucket_start"].dt.normalize().eq(day)]["location_id"].unique()):
                detail = week_coverage[(week_coverage["location_id"].eq(location_id)) &
                                       (week_coverage["bucket_start"].dt.normalize().eq(day))]
                stats = detail.groupby(["location_id", "bucket_start"], as_index=False).agg(
                    required_workers=("required_headcount", "sum"),
                    scheduled_workers=("scheduled_headcount", "sum"),
                    shortage=("shortage_headcount", "sum"),
                ).merge(forecast[["location_id", "bucket_start", "prediction"]], on=["location_id", "bucket_start"], how="left")
                slots = slot_lookup[(location_id, pd.Timestamp(day))]
                worksheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=title_end)
                title = worksheet.cell(row, 1, f"{pd.Timestamp(day):%A, %B %d, %Y} — {location_id}")
                title.font, title.fill, title.alignment = Font(bold=True, color="FFFFFF", size=12), HEADER_FILL, Alignment(horizontal="left")
                row += 1
                worksheet.cell(row, 1, "Time")
                for index, slot in enumerate(slots, start=2):
                    worksheet.cell(row, index, slot["label"]).data_type = "s"
                for index, label in enumerate(["Required workers (ordinary)", "Scheduled workers", "Shortage (ordinary)", "Raw forecast"], start=summary_start):
                    worksheet.cell(row, index, label)
                for column in range(1, title_end + 1):
                    cell = worksheet.cell(row, column)
                    cell.fill = HEADER_FILL if column < summary_start else SUMMARY_FILL
                    cell.font = Font(bold=True, color="FFFFFF" if column < summary_start else "000000")
                    cell.alignment = Alignment(horizontal="center", wrap_text=True)
                row += 1
                for stat in stats.sort_values("bucket_start").itertuples(index=False):
                    worksheet.cell(row, 1, stat.bucket_start.to_pydatetime()).number_format = "h:mm AM/PM"
                    for index, slot in enumerate(slots, start=2):
                        if slot["start"] <= stat.bucket_start < slot["end"]:
                            cell = worksheet.cell(row, index, slot["role_id"])
                            cell.data_type = "s"
                            role_colors.setdefault(slot["role_id"], ROLE_FILLS[len(role_colors) % len(ROLE_FILLS)])
                            cell.fill, cell.alignment = PatternFill("solid", fgColor=role_colors[slot["role_id"]]), Alignment(horizontal="center")
                    for index, value in enumerate([stat.required_workers, stat.scheduled_workers, stat.shortage, stat.prediction], start=summary_start):
                        cell = worksheet.cell(row, index, None if pd.isna(value) else value)
                        cell.fill, cell.alignment = SUMMARY_FILL, Alignment(horizontal="center")
                        cell.number_format = "0.0" if index == summary_start + 3 else "0"
                    row += 1
                row += 3
        worksheet.column_dimensions["A"].width = 13
        for column in range(2, max_worker_slots + 2):
            worksheet.column_dimensions[get_column_letter(column)].width = 15
        for column in range(summary_start, summary_start + 4):
            worksheet.column_dimensions[get_column_letter(column)].width = 17
    if not workbook.sheetnames:
        workbook.create_sheet("Schedule").append(["No staffing intervals in this scope."])
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
