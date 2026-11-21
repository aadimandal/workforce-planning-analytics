"""Add measure and policy detail to the existing anonymous role-slot workbook."""
from io import BytesIO
import json

import pandas as pd
from openpyxl import Workbook, load_workbook

from .workflow import write_plan_workbook


def workbook(result):
    plan = result["plan"]
    prediction = pd.DataFrame(result["demand"])
    primary = result["workbook_measure"]
    if plan["coverage"]:
        raw = pd.DataFrame(columns=["location_id", "bucket_start", "prediction"])
        if primary and result["origin"] == "forecast" and not prediction.empty:
            raw = prediction.loc[prediction.measure_id.eq(primary), ["location_id", "bucket_start", "prediction"]].copy()
        raw["bucket_start"] = pd.to_datetime(raw["bucket_start"])
        # The weekly grid shades staffed operating buckets. The detail sheet retains both paid endpoints.
        shifts = pd.DataFrame(plan["shifts"], columns=["location_id", "role_id", "coverage_start", "coverage_end", "headcount"])
        shifts = shifts.rename(columns={"coverage_start":"shift_start", "coverage_end":"shift_end"})
        book = load_workbook(BytesIO(write_plan_workbook(raw, {"coverage": pd.DataFrame(plan["coverage"]), "shifts": shifts})))
    else:
        book = Workbook()
        book.remove(book.active)
    sheets = [("Demand measures", result["demand"]), ("Staffing requirements", plan["coverage"]),
                       ("Role shifts", plan["shifts"]), ("Continuity", plan["continuity"]),
                       ("Fixed coverage", plan["fixed_coverage"]), ("Workload trace", plan["trace"])]
    if result.get("product_mix"):
        sheets.append(("Product forecasts",[dict(hierarchy=r["id"],**row) for r in result["product_mix"] for row in r["forecast"]]))
        sheets.append(("Group forecasts",[dict(hierarchy=r["id"],**row) for r in result["product_mix"] for row in r["groups"]]))
    if result.get("queue_recommendations"):
        rows=[]
        for key,q in result["queue_recommendations"].items():
            actual=plan["queue_validation"][key]
            rows.append(dict(periods=q["period_ids"],station=q["station"],compiled_servers=q["compiled_capacity"],
                             scheduled_servers=actual["servers"],candidate_target_met=q["candidate_target_met"],
                             scheduled_target_met=actual["target_met"],conditional_mean_queue=actual["mean_queue"],
                             conditional_mean_wait_started_seconds=actual["mean_wait_started_seconds"]))
        sheets.append(("Queue service targets",rows))
    for name, rows in sheets:
        sheet = book.create_sheet(name)
        if not rows:
            continue
        columns = list(dict.fromkeys(key for row in rows for key in row))
        sheet.append(columns)
        for row_number, row in enumerate(rows, start=2):
            values = [row.get(key) for key in columns]
            sheet.append([json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for v in values])
            for index in range(1, len(columns) + 1):
                cell = sheet.cell(row_number, index)
                if cell.data_type == "f":
                    cell.data_type = "s"
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
