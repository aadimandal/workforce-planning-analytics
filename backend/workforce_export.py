"""Manager-friendly XLSX exports of immutable named planning artifacts."""
from collections import Counter, defaultdict
from datetime import datetime
from io import BytesIO
from math import ceil

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from workbook_text import append_values


WAGE_FORMAT = '"$"#,##0.00;[Red]("$"#,##0.00)'
EXACT_WAGE_FORMAT = '"$"#,##0.0000;[Red]("$"#,##0.0000)'
LOCAL_TIME_FORMAT = "yyyy-mm-dd hh:mm"


def build_workforce_workbook(schedule, result, provenance, roster, approval=None):
    book = Workbook()
    book.remove(book.active)
    contacts = {person["worker_id"]: person["display_name"] for person in roster["employees"]}
    duplicate_labels = {name for name, count in Counter(contacts.values()).items() if count > 1}
    scope = schedule["scope"]
    assignments = result["assignments"]
    committed = set(approval["protected_assignment_ids"]) if approval else set(schedule["inherited_assignment_ids"])

    def label(name, employee):
        return f"{name} ({employee})" if name in duplicate_labels else name

    def sheet(title, headers, rows, currency=()):
        tab = book.create_sheet(title)
        append_values(tab, headers)
        for row in rows:
            append_values(tab, row)
        tab.freeze_panes = "A2"
        tab.auto_filter.ref = tab.dimensions
        tab.sheet_view.showGridLines = False
        tab.sheet_properties.pageSetUpPr.fitToPage = True
        tab.page_setup.orientation = "landscape"
        tab.page_setup.fitToWidth, tab.page_setup.fitToHeight = 1, 0
        tab.print_title_rows = "1:1"
        for cell in tab[1]:
            cell.fill = PatternFill("solid", fgColor="27554A")
            cell.font = Font(color="FFFFFF", bold=True)
        formats = dict(currency)
        for header, column in zip(headers, tab.columns):
            width = max(12, min(62, max(len(str(cell.value or "")) for cell in column) + 3))
            tab.column_dimensions[get_column_letter(column[0].column)].width = width
            for cell in column[1:]:
                if isinstance(cell.value, datetime):
                    cell.number_format = LOCAL_TIME_FORMAT
                elif header in formats:
                    cell.number_format = formats[header]
                elif isinstance(cell.value, str) and len(cell.value) >= width:
                    cell.alignment = Alignment(wrap_text=True, vertical="center")
                    lines = ceil(len(cell.value) / (width - 4))
                    tab.row_dimensions[cell.row].height = max(tab.row_dimensions[cell.row].height or 0, 16 * lines)
        return tab

    def times(row):
        return tuple(datetime.fromisoformat(row[key]) for key in ("coverage_start", "coverage_end", "shift_start", "shift_end"))

    overview_rows = [
        ("Status", "Approved plan" if approval else "Proposed plan"),
        ("Start date", scope["start"]), ("End date", scope["end"]),
        ("Location", scope["location"] or "All approved locations"),
        ("Active worker-hours", result["active_hours"]), ("Paid worker-hours", result["paid_hours"]),
        ("Uncovered worker-intervals", result["uncovered_worker_slots"]),
        ("Estimated wages (USD)", result["estimated_labor_cost"]),
        ("Protected assignments", len(committed)),
    ]
    if result.get("budget"):
        overview_rows.append(("Hard wage cap (USD)", result["budget"]["limit_cents"] / 100))
    if check := result.get("decision_verification"):
        if check["remaining_wage_cent_minutes"] is not None:
            overview_rows.append(("Remaining wage budget (USD)", check["remaining_wage_cent_minutes"] / 6000))
        if "employees_with_assignment_changes" in result.get("repair", {}):
            overview_rows.append(("Employees with added or removed assignments", result["repair"]["employees_with_assignment_changes"]))
    if "outstanding_wage_cent_minutes" in result:
        overview_rows.extend([
            ("Declared cancellation pay (USD)", result["outstanding_wage_cent_minutes"] / 6000),
            ("Total modeled wage cost including cancellation pay (USD)", result["total_wage_cent_minutes"] / 6000),
        ])
    overview = sheet("Schedule overview", ("Measure", "Value"), overview_rows)
    if check:
        sheet("Decision verification", ("Check", "Verified value"), ((key.replace("_", " "), value) for key, value in check.items()))
    for cell in overview["A"][1:]:
        if "USD" in cell.value:
            overview.cell(cell.row, 2).number_format = (EXACT_WAGE_FORMAT if cell.value.startswith("Total modeled")
                                                         else WAGE_FORMAT)

    sheet("Employee assignments", ("Employee", "Location", "Role", "Active start", "Active end", "Paid start", "Paid end",
          "Paid hours", "Applicable hourly wage (USD)", "Estimated wages (USD)", "Protected"),
          ((label(row["display_name"], row["worker_id"]), row["location_id"], row["role_id"], *times(row), row["paid_hours"],
            row["hourly_wage_cents"] / 100, row["labor_cost_sixtieth_cents"] / 6000, "Yes" if row["id"] in committed else "No")
           for row in assignments), (("Applicable hourly wage (USD)", WAGE_FORMAT), ("Estimated wages (USD)", EXACT_WAGE_FORMAT)))

    totals = defaultdict(lambda: [0, 0, 0])
    for row in assignments:
        group = totals[row["coverage_start"][:10], row["location_id"], row["role_id"]]
        group[0] += 1
        group[1] += row["paid_minutes"]
        group[2] += row["labor_cost_sixtieth_cents"]
    sheet("Daily staffing", ("Operating date", "Location", "Role", "Assignments", "Paid hours", "Estimated wages (USD)"),
          ((*key, count, minutes / 60, exact / 6000) for key, (count, minutes, exact) in sorted(totals.items())),
          (("Estimated wages (USD)", EXACT_WAGE_FORMAT),))
    sheet("Weekly staffing", ("Employee", "Workweek start", "Outside-plan paid hours", "Scheduled paid hours",
                             "Total paid hours", "Maximum paid hours"),
          ((label(contacts[row["worker_id"]], row["worker_id"]), row["week_start"], row["outside_plan"] / 60,
            row["scheduled"] / 60, row["total"] / 60, row["maximum"] / 60) for row in result["weekly_paid_minutes"]))

    ordinary = ((row["location_id"], datetime.fromisoformat(row["bucket_start"]), row["role_id"], "Role", row["required_headcount"],
                 row["scheduled_headcount"], row["shortage_headcount"]) for row in result["coverage"])
    fixed = ((row["location_id"], datetime.fromisoformat(row["bucket_start"]), ", ".join(row["eligible_roles"]), "Fixed minimum", row["minimum_headcount"],
              row["scheduled_headcount"], row["shortage_headcount"]) for row in result["fixed_coverage"])
    coverage = list(ordinary) + list(fixed)
    coverage_headers = ("Location", "Interval start", "Role or eligible roles", "Requirement type", "Required", "Assigned", "Shortage")
    sheet("Coverage", coverage_headers, coverage)
    sheet("Shortages", coverage_headers, (row for row in coverage if row[-1]))

    sheet("Protected commitments", ("Employee", "Location", "Role", "Active start", "Active end", "Paid start", "Paid end",
                                     "Paid minutes", "Preserved hourly wage (USD)"),
          ((label(row["display_name"], row["worker_id"]), row["location_id"], row["role_id"], *times(row),
            row["paid_minutes"], row["hourly_wage_cents"] / 100)
           for row in assignments if row["id"] in committed), (("Preserved hourly wage (USD)", WAGE_FORMAT),))

    comparison = result.get("comparison")
    if comparison:
        sheet("Revision summary", ("Scope", "Assignments", "Paid hours", "Estimated wages (USD)", "Uncovered worker-intervals"),
              ((caption, row["assignments"], row["paid_minutes"] / 60, row["wage_cent_minutes"] / 6000, row["uncovered_worker_slots"])
               for caption, row in (("Previous matching dates", comparison["previous_matched"]),
                                    ("Revised matching dates", comparison["current_matched"]),
                                    ("Appended dates", comparison["appended"]))), (("Estimated wages (USD)", EXACT_WAGE_FORMAT),))

    if repair := result.get("repair"):
        labels = {"minimum_disruption": "Minimum disruption", "lowest_cost": "Lowest cost",
                  "minimum_affected_employees": "Fewest affected employees"}
        sheet("Repair summary", ("Measure", "Value"), (
            ("Objective", labels[result["repair_objective"]]),
            ("Original assignments", repair["reference_assignments"]), ("Exact assignments preserved", repair["preserved_assignments"]),
            ("Assignment removals", repair["removed_assignments"]), ("Assignment additions", repair["added_assignments"]),
            ("Affected employees", repair.get("affected_employees", repair.get("employees_with_assignment_changes"))),
            ("Changed paid shift minutes", repair.get("changed_shift_minutes")),
            ("Maximum affected employees", repair.get("maximum_affected_employees")),
            ("Minimum retained assignments", repair.get("minimum_retained_assignments")),
            ("Uncovered worker-intervals", result["uncovered_worker_slots"]),
        ))
    if obligations := provenance.get("cancellation_obligations"):
        sheet("Released commitments", ("Employee", "Location", "Role", "Original paid start", "Original paid end", "Original paid minutes",
              "Original hourly wage (USD)", "Declared cancellation pay (USD)", "Release reason"),
              ((label(item["display_name"], original["worker_id"]),
                original["location_id"], original["role_id"], datetime.fromisoformat(original["paid_start"]),
                datetime.fromisoformat(original["paid_end"]), original["paid_minutes"], original["hourly_wage_cents"] / 100,
                item["cancellation_pay_cents"] / 100, item["reason"])
               for item in obligations for original in (item["original"],)),
              (("Original hourly wage (USD)", WAGE_FORMAT), ("Declared cancellation pay (USD)", WAGE_FORMAT)))

    assumptions = [
        ("Wages", "Modeled direct USD wages include exact paid minutes at the applicable hourly rate."),
        ("Rounding", "Displayed totals use cents. Assignment wages show four decimals. The hard cap uses integer cent-minutes."),
        ("Availability", "Only declared available paid intervals, after approved absences, can be assigned."),
        ("Coverage", "Shortages are measured in worker-intervals. Review the forecast and explicit coverage policy."),
        ("Approval", "Approval records a planning decision. This workbook does not publish shifts or update payroll."),
        ("Timezone", roster["timezone"]), ("Coverage policy", "Required" if schedule["coverage_policy"] == "required" else "Minimize authorized shortages"),
    ]
    if comparison:
        assumptions.append(("Revision comparison", f"Shortages use {comparison['common_intervals']} matching location/time intervals. "
                    f"The previous schedule has {comparison['previous_only_intervals']} and the revision has "
                    f"{comparison['current_only_intervals']} additional unmatched intervals on the matched dates."))
    if obligations:
        assumptions.append(("Cancellation pay", "Confirmed money-only obligations count against the hard cap. They do not add assigned hours or coverage."))
    sheet("Assumptions", ("Topic", "Meaning"), assumptions)
    technical_evidence = [
        ("Schedule version", schedule["id"]), ("Parent schedule", schedule["parent_schedule_id"]),
        ("Approval version", approval["id"] if approval else None),
        ("Source forecast run", schedule["source_run_id"]), ("Approved planning input", provenance["planning_input"]["id"]),
        ("Business configuration version", provenance["planning_input"]["configuration_version"]),
        ("Forecast timestamp-grid fingerprint", provenance["forecast_fingerprint"]),
        ("Roster version", roster["id"]), ("Availability version", schedule["availability_id"]),
        ("Solver", provenance["solver"]), ("SciPy version", provenance["scipy_version"]),
        ("Reconciled cost in cent-minutes", result["labor_cost_sixtieth_cents"]),
    ]
    if schedule.get("availability_change_id"):
        technical_evidence.extend([("Availability change review", schedule["availability_change_id"]),
                                   ("Authorized commitment release", schedule["release_id"])])
    if guided := provenance.get("guided_review"):
        technical_evidence.extend([
            ("Guided review", guided["id"]), ("Guided review revision", guided["revision"]),
            ("Guided approval source revision", guided["source_revision"]),
            ("Guided requirements fingerprint", guided["fingerprint"]),
            ("Original guided statement", guided["original_statement"]),
        ])
        sheet("Guided requirements", ("Employee ID", "Operation", "Location", "Absence start", "Absence end",
              "Confirmed availability version"),
              ((row["worker_id"], row["operation"], row["location_id"] or "All approved locations",
                datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"]), schedule["availability_id"])
               for row in guided["canonical"]["changes"]))
    sheet("Technical evidence", ("Reference", "Value"), technical_evidence)
    if formulation := provenance.get("availability_formulation"):
        sheet("Availability requirements",
              ("Source statement", "Requirement", "Resolved value", "Units", "Classification",
               "Confirmation", "Implemented by", "Worker ID", "Source clause", "Confirmed availability"),
              ((formulation["source"]["statement"], item["field"], item["value"], item["units"],
                item["classification"], item["confirmation"], item["implementation"], item.get("worker_id"),
                item.get("source_text"), item["result"]["availability_id"])
               for item in formulation["requirements"]))
    output = BytesIO()
    book.save(output)
    return output.getvalue()
