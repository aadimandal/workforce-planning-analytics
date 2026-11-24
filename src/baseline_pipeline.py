#!/usr/bin/env python3
"""
Staffing baseline and metric QA
===============================
Answers "what does this facility actually staff today?" over a chosen window,
from shift, payroll, revenue and attendance exports, and logs a pass/warn/fail
QA check behind every number so the result can be trusted and reproduced.

Built as the measured counterpart to a staffing-optimization model: the model
says how many staff a period needs, this says how many were actually there.

The script is source-agnostic. It expects tabular exports with the columns
listed in FILES/COLUMNS below; adapt those to your own system. A synthetic
sample is provided under data/sample/ so the pipeline can be run end to end
without any real records.

Usage
-----
  python baseline_pipeline.py --data-dir ./data/sample
  python baseline_pipeline.py --data-dir ./data/sample --flat-rate 15 --out out_r15
  python baseline_pipeline.py --data-dir ./data/sample --location-name "Site A" \
      --window-start 2026-08-03 --window-end 2026-08-16

Every assumption lives in CONFIG below or behind a command-line flag, and each
run writes an input-hashed manifest so results can be reproduced exactly.

Outputs land in ./baseline_outputs/ (CSVs, one Excel workbook, two charts).
"""
import argparse
import glob
import hashlib
import json
import os
import platform
import re
import sys
from datetime import datetime

import numpy as np
import pandas as pd

# ----------------------------------------------------------------------------
# CONFIG - edit here. Every assumption is labelled with its source.
# ----------------------------------------------------------------------------
CONFIG = {
    "data_dirs": ["."],                      # folders searched for the CSVs
    "location": {"customer_id": None,        # match on a numeric site id ...
                 "business_contains": None},  # ... or a substring of the site name
    "window_start": "2026-08-03",            # team-confirmed comparison window
    "window_end": "2026-08-16",              # inclusive
    "flat_rate": 16.0,                       # $/hour - ASSUMPTION, not a measured wage
    "trainer_filter": "task",                # 'task' | 'staff_type' | 'all'
    "task_values": ["Training"],             # Task labels counted as trainer coverage (TEAM DECISION - see results)
    "shift_source": "sales_metrics",         # 'sales_metrics' = task-tagged shift table; 'hourly_pay_details' = plain shift table
    "trainer_staff_type": "Staff",           # used by the staff_type sensitivity check
    "slot_minutes": 30,                      # planning grid
    "min_overlap_minutes": 15,               # overlap needed to count a trainer as 'present' in a slot
    "long_shift_hours": 12,                  # flag shifts longer than this
    "min_shift_hours": 1.0,                  # CLIENT RULE: no shift shorter than 1 hour
    "weekly_cap_hours": 40.0,                # CLIENT RULE: max paid hours per trainer per week
    "paid_gap_minutes": 60,                  # CLIENT RULE: gaps under this are paid, 60+ are unpaid
    "floor_trainers": 0,                     # minimum trainers per operating slot; 0 = no floor rule (no floor fill)
    # Operating hours per weekday (0=Mon .. 6=Sun), "HH:MM-HH:MM" or None for closed.
    # Example: weekdays 2-8 PM, weekends 10 AM-4 PM. Set to None to fall back to
    # the requirement file's own "Session Eligible?" column.
    "operating_hours": {0: "14:00-20:00", 1: "14:00-20:00", 2: "14:00-20:00", 3: "14:00-20:00",
                        4: "14:00-20:00", 5: "10:00-16:00", 6: "10:00-16:00"},
    "trailing_months": 12,                   # months of financial context
    "as_of": None,                           # default: today; current month is treated as partial
    "exclude_business_contains": [],         # site names to drop, e.g. test/demo accounts
    "requirement_workbook": None,            # staffing-requirement workbook; found automatically if left unset
    "out_dir": "baseline_outputs",
}

# File-name patterns per table: semantic names first, then original export names.
# Input tables, found by filename pattern. Adapt these to your own exports.
FILES = {
    "hourly_pay_details": ["shifts_*.csv", "hourly_pay_details_*.csv"],
    "staff_hourly_sales": ["shifts_tasked_*.csv", "staff_shift_tasks_*.csv"],
    "total_payroll": ["payroll_monthly_*.csv"],
    "revenue_full": ["revenue_*.csv"],
    "revenue_fact": ["revenue_fact_*.csv"],
    "membership_revenue": ["membership_revenue_*.csv"],
    "staff_selections": ["attendance_*.csv", "registrations_*.csv"],
    "sessions_pay": ["session_pay_*.csv"],
}

# The requirement workbook is found by these patterns when --requirement-workbook
# is not given. It supplies the model's required staff per period and (optionally)
# a paid-hours benchmark to compare against.
REQUIREMENT_PATTERNS = ["*requirement*.xlsx", "*staffing*model*.xlsx"]

QA = []
INPUTS = {}   # table -> {"file", "sha256", "rows"} for the run manifest


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def qa(check, status, detail=""):
    QA.append({"check": check, "status": status, "detail": detail})
    print(f"[{status:4s}] {check}: {detail}")


# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
def find_file(key, dirs):
    for d in dirs:
        for pat in FILES[key]:
            hits = sorted(glob.glob(os.path.join(d, pat)))
            if hits:
                return hits[0]
    return None


def read_table(key, cfg, required=True):
    path = find_file(key, cfg["data_dirs"])
    if path is None:
        if required:
            sys.exit(f"Missing required table '{key}'. Looked for {FILES[key]} in {cfg['data_dirs']}")
        qa(f"table:{key}", "INFO", "not found - related checks skipped")
        return None
    df = pd.read_csv(path, low_memory=False)
    INPUTS[key] = {"file": os.path.basename(path), "sha256": sha256(path), "rows": int(len(df))}
    qa(f"table:{key}", "INFO", f"{os.path.basename(path)} rows={len(df):,}")
    return df


def to_date(s):
    d = pd.to_datetime(s, format="%B %d, %Y", errors="coerce")
    miss = d.isna() & s.notna()
    if miss.any():
        d[miss] = pd.to_datetime(s[miss], errors="coerce")
    return d


def clock_minutes(s):
    t = pd.to_datetime(s, format="%I:%M %p", errors="coerce")
    miss = t.isna() & s.notna()
    if miss.any():
        t[miss] = pd.to_datetime(s[miss], errors="coerce")
    return t.dt.hour * 60 + t.dt.minute


def clean_id(s):
    """IDs can arrive as text with thousands separators ('30,254'); make them numeric."""
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")


def clean_num(s):
    """Money/hour fields can arrive as text with thousands separators ('1,198.59')."""
    return pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip(), errors="coerce")


def norm_task(s):
    return s.astype(str).str.strip().str.replace(r"\s+", " ", regex=True).str.casefold()


# Some exports carry the site name in a second column; the first non-null wins.
SITE_NAME_COLS = ["Business", "Site Name"]


def business_name(df):
    """Site name, taking the first of SITE_NAME_COLS that has a value."""
    b = pd.Series(np.nan, index=df.index, dtype=object)
    for col in SITE_NAME_COLS:
        if col in df.columns:
            b = b.where(b.notna(), df[col])
    return b.astype(str)


def in_location(df, cfg):
    loc = cfg["location"]
    if loc["customer_id"] is not None:
        return clean_id(df["Customer ID"]) == loc["customer_id"]
    return business_name(df).str.contains(loc["business_contains"], case=False, na=False, regex=False)


def drop_test_rows(df, cfg, name):
    if not cfg["exclude_business_contains"]:
        return df
    if not any(c in df.columns for c in SITE_NAME_COLS):
        return df
    pat = "|".join(re.escape(p) for p in cfg["exclude_business_contains"])
    bad = business_name(df).str.contains(pat, case=False, na=False)
    if bad.any():
        qa(f"test rows removed ({name})", "INFO", f"{int(bad.sum()):,} rows matching {cfg['exclude_business_contains']}")
    return df[~bad]


def in_operating_hours(slot_start, cfg):
    """True where the slot falls inside the client-confirmed opening hours."""
    oh = cfg.get("operating_hours")
    if not oh:
        return None
    mins = slot_start.dt.hour * 60 + slot_start.dt.minute
    dow = slot_start.dt.dayofweek
    keep = pd.Series(False, index=slot_start.index)
    for d, window in oh.items():
        if not window:
            continue
        a, b = window.split("-")
        lo = int(a[:2]) * 60 + int(a[3:5])
        hi = int(b[:2]) * 60 + int(b[3:5])
        keep |= (dow == int(d)) & (mins >= lo) & (mins < hi)
    return keep


def location_label(cfg):
    loc = cfg["location"]
    return f"customer_id={loc['customer_id']}" if loc["customer_id"] is not None else loc["business_contains"]


# ----------------------------------------------------------------------------
# labor baseline
# ----------------------------------------------------------------------------
def build_shifts(hd, cfg):
    hd = hd.copy()
    hd["date"] = to_date(hd["Date"])
    bad = int(hd["date"].isna().sum())
    qa("hourly details: dates parse", "PASS" if bad == 0 else "FAIL", f"{bad:,} unparseable dates")
    hd = hd.dropna(subset=["date"])
    hd["Staff ID"] = clean_id(hd["Staff ID"])
    no_id = int(hd["Staff ID"].isna().sum())
    if no_id:
        qa("hourly details: rows without a numeric Staff ID", "WARN", f"{no_id:,} rows dropped")
        hd = hd.dropna(subset=["Staff ID"])
    open_n = int(clean_num(hd["Shift Duration"]).isna().sum())
    qa("hourly details: shifts missing duration/end time", "PASS" if open_n == 0 else "WARN",
       f"{open_n:,} shifts (still clocked in?) counted as 0 hours")

    start_min = clock_minutes(hd["Shift Start Time"])
    end_min = clock_minutes(hd["Shift End Time"])
    hd["start_min"] = start_min.fillna(-1).astype(int)
    hd["start_ts"] = hd["date"] + pd.to_timedelta(start_min.fillna(0), unit="m")
    hd["dur_h"] = clean_num(hd["Shift Duration"]).fillna(0.0)
    hd["end_ts"] = hd["start_ts"] + pd.to_timedelta(hd["dur_h"] * 60, unit="m")
    hd["rate"] = clean_num(hd["Hourly Rate"]).fillna(0.0)
    hd["amount"] = clean_num(hd["Amount Earned"]).fillna(0.0)

    # QA: listed end time vs start + duration (overnight shifts wrap past midnight)
    listed_end = hd["date"] + pd.to_timedelta(end_min.fillna(0), unit="m")
    listed_end = listed_end.where(listed_end >= hd["start_ts"], listed_end + pd.Timedelta(days=1))
    mismatch = ((listed_end - hd["end_ts"]).abs() > pd.Timedelta(minutes=5)) & end_min.notna() & start_min.notna()
    share = mismatch.mean()
    qa("hourly details: end time = start + duration", "PASS" if share < 0.01 else "WARN",
       f"{int(mismatch.sum()):,} shifts ({share:.1%}) differ by >5 min")

    paid_ok = ((hd["rate"] * hd["dur_h"] - hd["amount"]).abs() <= np.maximum(0.05, 0.01 * hd["amount"].abs()))
    qa("hourly details: rate x duration = amount (within 1%)", "PASS" if paid_ok.mean() >= 0.99 else "WARN",
       f"{paid_ok.mean():.2%} of shifts tie out")
    return hd


def attach_task(shifts, cfg):
    """Hourly Pay Details has no Task column. Staff Hourly Sales Metrics does, with the same shift grain.
    Join on Staff ID + Date + Start Time and log how well it matches."""
    if "Task" in shifts.columns or cfg["trainer_filter"] != "task":
        return shifts
    st = read_table("staff_hourly_sales", cfg, required=False)
    if st is None:
        return shifts  # apply_trainer_filter will fall back and log a FAIL
    st = drop_test_rows(st, cfg, "staff_hourly_sales")
    st = st.copy()
    st["date"] = to_date(st["Date"])
    st["start_min"] = clock_minutes(st["Start Time"]).fillna(-1).astype(int)
    st["Staff ID"] = clean_id(st["Staff ID"])
    st = st.dropna(subset=["Staff ID", "date"])
    key = ["Staff ID", "date", "start_min"]
    dups = int(st.duplicated(key).sum())
    qa("task merge: duplicate shift keys in sales metrics", "PASS" if dups == 0 else "WARN",
       f"{dups:,} duplicate Staff ID+Date+Start Time rows (first kept)")
    st = st.drop_duplicates(key)[key + ["Task"]]
    out = shifts.copy()
    out = out.merge(st, on=key, how="left")
    hit = out["Task"].notna()
    hrs = out["dur_h"].sum()
    hr_rate = out.loc[hit, "dur_h"].sum() / hrs if hrs else 0.0
    status = "PASS" if hit.mean() >= 0.99 else ("WARN" if hit.mean() >= 0.90 else "FAIL")
    qa("task merge: shifts matched to a Task", status,
       f"{hit.mean():.1%} of shifts / {hr_rate:.1%} of hours matched; unmatched shifts are dropped by the Task filter")
    qa("task merge: Task values", "INFO", f"{norm_task(out['Task']).value_counts().to_dict()}")
    return out


def apply_trainer_filter(sh, cfg):
    mode = cfg["trainer_filter"]
    if mode == "task":
        if "Task" in sh.columns:
            wanted = {str(v).strip().casefold() for v in cfg["task_values"]}
            out = sh[norm_task(sh["Task"]).isin(wanted)]
            seen = norm_task(sh["Task"]).value_counts().to_dict()
            if out.empty:
                qa("trainer filter", "FAIL", f"No shifts with Task in {sorted(wanted)}. Values seen: {seen}")
            else:
                qa("trainer filter", "PASS", f"Task in {sorted(wanted)} keeps {len(out):,} of {len(sh):,} shifts")
            qa("trainer filter: Task labels in data", "INFO", f"{len(seen)} distinct labels - confirm which count as trainer coverage: {seen}")
            return out
        qa("trainer filter", "FAIL",
           "No 'Task' column in hourly pay details - fell back to Staff Type. "
           "Task lives in another export; merge it before trusting trainer hours.")
        mode = "staff_type"
    if mode == "staff_type":
        out = sh[sh["Staff Type"].astype(str).str.strip().str.casefold() == cfg["trainer_staff_type"].casefold()]
        qa("trainer filter", "WARN", f"Staff Type == '{cfg['trainer_staff_type']}' keeps {len(out):,} of {len(sh):,} "
           "(includes non-training work if staff do bar/admin)")
        return out
    qa("trainer filter", "WARN", "no filter applied - all staff counted")
    return sh


def overlap_hours(sh):
    s = sh.sort_values(["Staff ID", "start_ts"])
    prev_end = s.groupby("Staff ID")["end_ts"].transform(lambda x: x.cummax().shift(1))
    ov = (np.minimum(s["end_ts"], prev_end) - s["start_ts"]).dt.total_seconds().div(3600).clip(lower=0).fillna(0)
    return float(ov.sum()), int((ov > 0).sum())


def slot_coverage(sh, start, end, cfg):
    slot = pd.Timedelta(minutes=cfg["slot_minutes"])
    t0, t1 = start, end + pd.Timedelta(days=1)
    slots = pd.date_range(t0, t1, freq=slot, inclusive="left")
    n = len(slots)
    equiv = np.zeros(n)
    present = np.zeros(n)
    slot_min = cfg["slot_minutes"]
    for s, e in zip(sh["start_ts"], sh["end_ts"]):
        if e <= t0 or s >= t1 or e <= s:
            continue
        i0 = max(0, int((s - t0) / slot))
        i1 = min(n - 1, int((e - t0 - pd.Timedelta(seconds=1)) / slot))
        for i in range(i0, i1 + 1):
            a = max(s, slots[i])
            b = min(e, slots[i] + slot)
            m = (b - a).total_seconds() / 60.0
            if m > 0:
                equiv[i] += m / slot_min
                if m >= cfg["min_overlap_minutes"]:
                    present[i] += 1
    return pd.DataFrame({"slot_start": slots, "date": slots.normalize(),
                         "slot": slots.strftime("%H:%M"), "trainer_equiv": equiv, "trainers_present": present})


def load_requirement(path, start, end):
    raw = pd.read_excel(path, sheet_name="Coverage Audit", header=None)
    hdr = raw.index[raw.iloc[:, 0].astype(str).str.strip() == "Date"]
    if len(hdr) == 0:
        return None, {}
    h = hdr[0]
    cov = raw.iloc[h + 1:].copy()
    cov.columns = [str(c).strip() for c in raw.iloc[h]]
    cov["Date"] = pd.to_datetime(cov["Date"], errors="coerce")
    cov = cov.dropna(subset=["Date"])
    full_start, full_end = cov["Date"].min(), cov["Date"].max()
    cov = cov[(cov["Date"] >= start) & (cov["Date"] <= end)]
    cov["Slot Start"] = cov["Slot Start"].astype(str).str.slice(0, 5)
    for c in ("Required Trainers", "Scheduled Trainers"):
        cov[c] = pd.to_numeric(cov[c], errors="coerce").fillna(0)
    bench = {}
    try:
        osm = pd.read_excel(path, sheet_name="Optimization Summary", header=None)
        for _, r in osm.iterrows():
            if str(r.iloc[0]).strip() == "Two-week paid trainer hours":
                bench["benchmark_paid_hours"] = float(r.iloc[1])
            if str(r.iloc[0]).strip() == "Estimated labor cost":
                bench["benchmark_labor_cost"] = float(r.iloc[1])
    except Exception as exc:  # noqa: BLE001
        qa("requirement workbook: optimization summary", "WARN", f"could not read ({exc})")
    if bench and not (start == full_start and end == full_end):
        qa("requirement workbook: benchmark window", "WARN",
           f"benchmark covers {full_start.date()} to {full_end.date()}; not comparable to this window, so it is not reported")
        bench = {}
    return cov, bench



def rule_compliance(trainers, in_win, start, end, cfg, add):
    """Check the actual schedule against the client-confirmed operating rules."""
    # minimum shift length
    short = in_win[(in_win["dur_h"] > 0) & (in_win["dur_h"] < cfg["min_shift_hours"])]
    qa("rule: no shift under minimum length", "PASS" if short.empty else "WARN",
       f"{len(short):,} window shifts under {cfg['min_shift_hours']}h ({short['dur_h'].sum():,.1f} h)")
    add("shifts_below_min_length", int(len(short)), "count", "client_rule", f"minimum shift {cfg['min_shift_hours']}h")

    # weekly hours cap (Monday-Sunday weeks that touch the window)
    t = trainers.copy()
    t["week"] = t["start_ts"].dt.to_period("W-SUN").dt.start_time
    wk = t[(t["week"] >= start.to_period("W-SUN").start_time) & (t["week"] <= end.to_period("W-SUN").start_time)]
    hrs = wk.groupby(["Staff ID", "week"])["dur_h"].sum()
    over = hrs[hrs > cfg["weekly_cap_hours"]]
    qa("rule: weekly hours cap", "PASS" if over.empty else "WARN",
       f"{len(over):,} trainer-weeks over {cfg['weekly_cap_hours']:.0f}h; max {hrs.max() if len(hrs) else 0:,.1f}h")
    add("trainer_weeks_over_cap", int(len(over)), "count", "client_rule", f"cap {cfg['weekly_cap_hours']:.0f}h/week")
    add("max_trainer_weekly_hours", round(float(hrs.max()), 2) if len(hrs) else np.nan, "hours", "data")

    # gaps between consecutive shifts of the same trainer on the same day
    s = in_win.assign(day=in_win["start_ts"].dt.normalize()).sort_values(["Staff ID", "day", "start_ts"])
    prev_end = s.groupby(["Staff ID", "day"])["end_ts"].transform(lambda x: x.cummax().shift(1))
    gap_min = (s["start_ts"] - prev_end).dt.total_seconds() / 60.0
    short_gap = gap_min[(gap_min > 0) & (gap_min < cfg["paid_gap_minutes"])]
    long_gap = gap_min[gap_min >= cfg["paid_gap_minutes"]]
    qa("rule: gaps under 60 min are paid", "PASS" if short_gap.empty else "WARN",
       f"{len(short_gap):,} short gaps ({short_gap.sum() / 60:,.1f} h) sit between separate clock-ins, so they are "
       "unpaid in the records but should be paid under the rule")
    add("short_gap_hours_to_add", round(float(short_gap.sum() / 60), 2), "hours", "client_rule",
        "gaps under 60 min between a trainer's shifts; paid but not in Shift Duration")
    add("split_day_gaps_60plus", int(len(long_gap)), "count", "data", "allowed; unpaid; most trainers prefer not to split")
    return float(short_gap.sum() / 60)

# ----------------------------------------------------------------------------
# financial baseline
# ----------------------------------------------------------------------------
def monthly_financials(rev, pay, hours_all, hours_trainer, cfg, as_of):
    last_complete = (as_of.replace(day=1) - pd.Timedelta(days=1)).replace(day=1)
    first = last_complete - pd.DateOffset(months=cfg["trailing_months"] - 1)

    rev = rev.copy()
    rev["month"] = to_date(rev["Date"]).dt.to_period("M").dt.to_timestamp()
    amt = pd.to_numeric(rev["Amount"], errors="coerce").fillna(0.0)
    rev["gross"] = amt.where(amt > 0, 0.0)
    rev["refunds"] = amt.where(amt < 0, 0.0)
    r = rev.groupby("month")[["gross", "refunds"]].sum()
    r["net_revenue"] = r["gross"] + r["refunds"]

    p = pay.copy()
    p["month"] = to_date(p["Month"]).dt.to_period("M").dt.to_timestamp()
    p = p.groupby("month")[["Hourly Amount Earned", "Session Amount Earned", "Total Amount Earned"]].sum()
    p.columns = ["payroll_hourly", "payroll_session", "payroll_total"]

    m = r.join(p, how="outer").join(hours_all.rename("paid_hours_all_staff"), how="outer") \
        .join(hours_trainer.rename("paid_hours_trainers"), how="outer").fillna(0.0)
    m = m[(m.index >= first) & (m.index <= last_complete)].copy()
    m["payroll_pct_net_revenue"] = np.where(m["net_revenue"] > 0, m["payroll_total"] / m["net_revenue"], np.nan)
    m["net_revenue_per_trainer_hour"] = np.where(m["paid_hours_trainers"] > 0,
                                                 m["net_revenue"] / m["paid_hours_trainers"], np.nan)
    m.index.name = "month"
    qa("financials: partial month excluded", "INFO",
       f"as_of={as_of.date()}; kept {first.date()} -> {last_complete.date()}")
    return m.reset_index()


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def main(cfg):
    start = pd.Timestamp(cfg["window_start"])
    end = pd.Timestamp(cfg["window_end"])
    as_of = pd.Timestamp(cfg["as_of"]) if cfg["as_of"] else pd.Timestamp.today().normalize()
    os.makedirs(cfg["out_dir"], exist_ok=True)
    if not cfg["requirement_workbook"]:
        for d in cfg["data_dirs"]:
            hits = [h for pat in REQUIREMENT_PATTERNS for h in sorted(glob.glob(os.path.join(d, pat)))]
            if hits:
                cfg["requirement_workbook"] = hits[0]
                qa("requirement workbook: found automatically", "INFO", os.path.basename(hits[0]))
                break
    run_id = f"baseline_actual_{start:%Y%m%d}_{end:%Y%m%d}"
    loc = location_label(cfg)
    results = []

    def add(metric, value, unit, source, notes=""):
        results.append({"run_id": run_id, "scenario": "actual_baseline", "location": loc,
                        "period_start": start.date(), "period_end": end.date(), "metric": metric,
                        "value": value, "unit": unit, "parameter_source": source,
                        "seed": "n/a", "solver": "n/a", "notes": notes})

    # ---------------- labor ----------------
    if cfg["shift_source"] == "sales_metrics":
        hd = read_table("staff_hourly_sales", cfg).rename(
            columns={"Start Time": "Shift Start Time", "End Time": "Shift End Time"})
        qa("shift source", "INFO", "using the task-tagged shift table (has Task, rate, duration and pay)")
    else:
        hd = read_table("hourly_pay_details", cfg)
    hd = drop_test_rows(hd, cfg, "shift table")
    hd = hd[in_location(hd, cfg)]
    if hd.empty:
        sys.exit(f"No hourly pay rows for location {loc}. Check --location-name / --location-customer-id.")
    shifts = build_shifts(hd, cfg)
    shifts = attach_task(shifts, cfg)

    long_n = int((shifts["dur_h"] > cfg["long_shift_hours"]).sum())
    qa("hourly details: very long shifts", "PASS" if long_n == 0 else "WARN",
       f"{long_n:,} shifts longer than {cfg['long_shift_hours']}h")
    zero_dur = int((shifts["dur_h"] <= 0).sum())
    qa("hourly details: zero-length shifts", "PASS" if zero_dur == 0 else "WARN", f"{zero_dur:,} shifts")
    zr = shifts["rate"] <= 0
    qa("hourly details: zero-rate shifts", "PASS" if zr.mean() < 0.01 else "WARN",
       f"{zr.mean():.1%} of shifts ({shifts.loc[zr, 'dur_h'].sum():,.1f} h) have no hourly rate - cost uses flat rate too")
    qa("staff classification", "INFO",
       f"Staff Type: {shifts['Staff Type'].value_counts(dropna=False).to_dict()}; "
       f"Role blank on {shifts['Role'].isna().mean():.0%} of shifts")

    trainers = apply_trainer_filter(shifts, cfg)
    in_win = trainers[(trainers["start_ts"] >= start) & (trainers["start_ts"] < end + pd.Timedelta(days=1))]
    qa("window has shifts", "PASS" if len(in_win) else "FAIL", f"{len(in_win):,} trainer shifts start in the window")
    if in_win.empty:
        pd.DataFrame(QA).to_csv(os.path.join(cfg["out_dir"], "qa_log.csv"), index=False)
        sys.exit("Stopped: no trainer shifts in the window after filtering. Check the Task merge and trainer filter "
                 f"above (QA log saved to {cfg['out_dir']}/qa_log.csv).")

    lw = in_win[in_win["dur_h"] > cfg["long_shift_hours"]]
    qa("window: shifts over the long-shift threshold", "PASS" if lw.empty else "WARN",
       f"{len(lw):,} window shifts over {cfg['long_shift_hours']}h ({lw['dur_h'].sum():,.1f} h) - likely missed clock-outs")
    add("window_shifts_over_long_threshold", int(len(lw)), "count", "data", f"longer than {cfg['long_shift_hours']}h")

    ov_h, ov_n = overlap_hours(in_win)
    qa("overlapping shifts (same staff)", "PASS" if ov_n == 0 else "WARN",
       f"{ov_n:,} shifts overlap an earlier shift ({ov_h:,.1f} h would be double counted)")

    raw_h = float(in_win["dur_h"].sum())
    add("trainer_paid_hours", round(raw_h, 2), "hours", "data", "sum of Shift Duration; overlaps not removed")
    add("trainer_paid_hours_deduplicated", round(raw_h - ov_h, 2), "hours", "data", "overlapping shifts of the same staff removed")
    add("trainer_shifts", int(len(in_win)), "count", "data")
    add("distinct_trainers", int(in_win["Staff ID"].nunique()), "count", "data")
    add("labor_cost_actual_rates", round(float(in_win["amount"].sum()), 2), "USD", "data",
        "Amount Earned; zero-rate shifts contribute $0")
    known = in_win["rate"] > 0
    cost_filled = float(in_win.loc[known, "amount"].sum() + in_win.loc[~known, "dur_h"].sum() * cfg["flat_rate"])
    add("labor_cost_missing_rates_filled", round(cost_filled, 2), "USD", "client_assumption",
        f"recorded pay where a rate exists; $0 rates treated as missing (client-confirmed) and filled at ${cfg['flat_rate']:.2f}/h")
    add("zero_rate_hours", round(float(in_win.loc[in_win["rate"] <= 0, "dur_h"].sum()), 2), "hours", "data")
    add("mean_shift_length", round(float(in_win["dur_h"].mean()), 2) if len(in_win) else np.nan, "hours", "data")
    gap_h = rule_compliance(trainers, in_win, start, end, cfg, add)
    add("trainer_paid_hours_policy_adjusted", round(raw_h + gap_h, 2), "hours", "derived",
        "paid hours + short gaps; compare this to the model's paid-hour benchmark")

    if "Task" in shifts.columns:
        w_all = shifts[(shifts["start_ts"] >= start) & (shifts["start_ts"] < end + pd.Timedelta(days=1))]
        for task, h in w_all.groupby(norm_task(w_all["Task"]))["dur_h"].sum().items():
            add(f"window_hours_task_{re.sub(r'[^a-z0-9]+', '_', task.lower())}", round(float(h), 2), "hours", "data",
                "all staff, split by Task")

    # session pay (optional table): separate pay stream, checked for the window
    sp = read_table("sessions_pay", cfg, required=False)
    sp_month = None
    if sp is not None:
        sp = drop_test_rows(sp, cfg, "sessions_pay")
        sp = sp[in_location(sp, cfg)].copy()
        sp["d"] = to_date(sp["Date"])
        sp["amt"] = clean_num(sp["Amount Earned"]).fillna(0.0)
        spw = sp[(sp["d"] >= start) & (sp["d"] <= end)]
        add("session_pay_events", int(len(spw)), "count", "data")
        add("session_pay_total", round(float(spw["amt"].sum()), 2), "USD", "data", "Sessions Pay, same location and window")
        qa("session pay in window", "INFO", f"{len(spw):,} events, {int((spw['amt'] > 0).sum()):,} paid, ${spw['amt'].sum():,.2f}")
        sp_month = sp.assign(month=sp["d"].dt.to_period("M").dt.to_timestamp()).groupby("month")["amt"].sum()

    # sensitivity: how much does the trainer definition matter?
    st = shifts[(shifts["Staff Type"].astype(str).str.casefold() == cfg["trainer_staff_type"].casefold()) &
                (shifts["start_ts"] >= start) & (shifts["start_ts"] < end + pd.Timedelta(days=1))]
    all_w = shifts[(shifts["start_ts"] >= start) & (shifts["start_ts"] < end + pd.Timedelta(days=1))]
    add("sensitivity_paid_hours_staff_type_only", round(float(st["dur_h"].sum()), 2), "hours", "team_definition")
    add("sensitivity_paid_hours_all_staff", round(float(all_w["dur_h"].sum()), 2), "hours", "team_definition")

    # daily hours
    daily = in_win.assign(day=in_win["start_ts"].dt.normalize(),
                          cost_filled=np.where(in_win["rate"] > 0, in_win["amount"], in_win["dur_h"] * cfg["flat_rate"])
                          ).groupby("day").agg(
        paid_hours=("dur_h", "sum"), shifts=("dur_h", "size"), trainers=("Staff ID", "nunique"),
        cost_recorded=("amount", "sum"), cost_missing_rates_filled=("cost_filled", "sum")
    ).reindex(pd.date_range(start, end), fill_value=0)
    daily.index.name = "date"

    # ---------------- coverage vs modeled requirement ----------------
    slots = slot_coverage(in_win, start, end, cfg)
    cov_out = slots.copy()
    cov_daily = pd.DataFrame()
    if cfg["requirement_workbook"] and os.path.exists(cfg["requirement_workbook"]):
        fill_h = None
        fri, bench = load_requirement(cfg["requirement_workbook"], start, end)
        if fri is not None and len(fri):
            merged = slots.merge(fri, left_on=["date", "slot"], right_on=["Date", "Slot Start"], how="left")
            oh = in_operating_hours(merged["slot_start"], cfg)
            if oh is not None:
                elig = oh
                qa("operating frame", "INFO",
                   f"client-confirmed opening hours: {int(elig.sum()):,} operating slots "
                   f"(the requirement file's own eligibility column would give {int((merged['Session Eligible?'].astype(str).str.strip().str.lower() == 'yes').sum()):,})")
            else:
                elig = merged["Session Eligible?"].astype(str).str.strip().str.lower() == "yes"
                qa("operating frame", "WARN",
                   "no operating hours configured - falling back to the workbook's 'Session Eligible?' proxy")
            cov_out["in_operating_hours"] = elig.values
            e = merged[elig]
            qa("operating slots matched", "PASS" if len(e) else "FAIL", f"{len(e):,} operating slots in the window")
            if len(e):
                below = e["trainers_present"] < e["Required Trainers"]
                add("operating_slots", int(len(e)), "count",
                    "client_rule" if oh is not None else "model_output",
                    "client-confirmed opening hours" if oh is not None else "requirement file 'Session Eligible?' proxy")
                floor = cfg["floor_trainers"]
                if floor and floor > 0:
                    add("share_operating_slots_below_floor", round(float((e["trainers_present"] < floor).mean()), 4),
                        "share", "client_rule", f"minimum of {floor} trainers per operating slot")
                    fill_h = float((floor - e["trainers_present"]).clip(lower=0).sum() * cfg["slot_minutes"] / 60.0)
                    add("floor_fill_hours", round(fill_h, 2), "hours", "client_rule",
                        "hours needed to lift every operating slot to the minimum; unrecorded only while a minimum-coverage rule applies")
                    add("trainer_hours_floor_adjusted", round(raw_h + fill_h, 2), "hours", "derived",
                        "recorded trainer hours + floor fill = lower bound on true staffing")
                    add("labor_cost_floor_adjusted", round(cost_filled + fill_h * cfg["flat_rate"], 2), "USD",
                        "client_assumption", f"missing rates filled + floor fill hours at ${cfg['flat_rate']:.2f}/h")
                else:
                    qa("minimum-coverage rule", "INFO",
                       "no minimum trainers per slot - recorded hours are reported as-is, with no floor fill")
                    add("slots_with_no_trainer_recorded", int((e["trainers_present"] == 0).sum()), "count", "data",
                        "operating slots with no trainer clocked in")
                add("mean_trainers_present_operating", round(float(e["trainers_present"].mean()), 2), "trainers", "data")
                add("mean_required_trainers_operating", round(float(e["Required Trainers"].mean()), 2), "trainers", "model_output")
                add("required_trainer_hours_operating", round(float(e["Required Trainers"].sum() * cfg["slot_minutes"] / 60.0), 2),
                    "hours", "model_output", "model requirement summed over operating slots only")
                add("recorded_over_required_operating",
                    round(raw_h / float(e["Required Trainers"].sum() * cfg["slot_minutes"] / 60.0), 4)
                    if e["Required Trainers"].sum() else np.nan, "share", "derived",
                    "USE THIS: recorded trainer hours as a share of the model requirement, same operating frame")
                add("share_operating_slots_below_requirement", round(float(below.mean()), 4), "share", "model_output",
                    "PROXY - compares scheduled shifts to the q90 requirement; not proof of understaffing")
                add("trainer_slots_below_requirement", float((e["Required Trainers"] - e["trainers_present"]).clip(lower=0).sum()),
                    "trainer-slots", "model_output")
                add("trainer_slots_above_requirement", float((e["trainers_present"] - e["Required Trainers"]).clip(lower=0).sum()),
                    "trainer-slots", "model_output")
            off = merged[~elig]
            off_h = float(off["trainer_equiv"].sum() * cfg["slot_minutes"] / 60.0)
            add("trainer_hours_outside_operating_slots", round(off_h, 2), "hours", "data",
                "hours worked outside the operating frame")
            for k, v in bench.items():
                add(k, v, "hours" if "hours" in k else "USD", "model_output", "requirement workbook: modeled lower bound")
            if "benchmark_paid_hours" in bench:
                add("recorded_minus_benchmark_paid_hours", round(raw_h - bench["benchmark_paid_hours"], 2), "hours", "derived",
                    "recorded hours only - understates actual staffing (missing clock records)")
                if fill_h is not None:
                    add("floor_adjusted_minus_benchmark_paid_hours",
                        round(raw_h + fill_h - bench["benchmark_paid_hours"], 2), "hours", "derived",
                        "USE THIS for the comparison: floor-adjusted actual minus model benchmark")
            cov_daily = merged.assign(elig=elig).groupby("date").apply(
                lambda g: pd.Series({
                    "eligible_slots": int(g["elig"].sum()),
                    "slots_below_requirement": int(((g["trainers_present"] < g["Required Trainers"]) & g["elig"]).sum()),
                    "mean_present_eligible": g.loc[g["elig"], "trainers_present"].mean(),
                    "mean_required_eligible": g.loc[g["elig"], "Required Trainers"].mean()}), include_groups=False)
        else:
            qa("requirement workbook: coverage audit", "WARN", "no rows for the window - coverage comparison skipped")
    else:
        qa("requirement workbook", "INFO", "not provided - coverage comparison skipped (use --requirement-workbook)")

    # ---------------- financials ----------------
    rev = read_table("revenue_full", cfg, required=False)
    pay = read_table("total_payroll", cfg, required=False)
    fin = pd.DataFrame()
    if rev is None or pay is None:
        qa("financials", "INFO", "Revenue Full and/or Total Payroll not found - financial baseline skipped")
    else:
        rev = drop_test_rows(rev, cfg, "revenue_full")
        rev = rev[in_location(rev, cfg)]
        pay = drop_test_rows(pay, cfg, "total_payroll")
        pay = pay[in_location(pay, cfg)].copy()
        rev = rev.copy()
        rev["Amount"] = clean_num(rev["Amount"]).fillna(0.0)
        for c in ("Hourly Amount Earned", "Session Amount Earned", "Total Amount Earned"):
            pay[c] = clean_num(pay[c]).fillna(0.0)
        chk = (pay["Hourly Amount Earned"] + pay["Session Amount Earned"] - pay["Total Amount Earned"]).abs() <= 0.01
        qa("payroll: hourly + session = total", "PASS" if chk.all() else "FAIL", f"{int((~chk).sum()):,} rows differ")

        sh_all = shifts.assign(month=shifts["start_ts"].dt.to_period("M").dt.to_timestamp())
        hours_all = sh_all.groupby("month")["dur_h"].sum()
        tr_m = trainers.assign(month=trainers["start_ts"].dt.to_period("M").dt.to_timestamp())
        hours_tr = tr_m.groupby("month")["dur_h"].sum()
        fin = monthly_financials(rev, pay, hours_all, hours_tr, cfg, as_of)
        tc = tr_m.assign(c=np.where(tr_m["rate"] > 0, tr_m["amount"], tr_m["dur_h"] * cfg["flat_rate"])).groupby("month")["c"].sum()
        fin["trainer_cost_missing_rates_filled"] = fin["month"].map(tc).fillna(0.0)
        fin["trainer_cost_missing_rates_filled_pct_net_revenue"] = np.where(
            fin["net_revenue"] > 0, fin["trainer_cost_missing_rates_filled"] / fin["net_revenue"], np.nan)

        # payroll tie-out: shift detail vs monthly payroll aggregate
        amt_m = sh_all.groupby("month")["amount"].sum()
        pay_m = fin.set_index("month")["payroll_hourly"]
        j = pd.concat([amt_m.rename("detail"), pay_m.rename("payroll")], axis=1).dropna()
        j = j[j["payroll"] > 0]
        if len(j):
            rel = ((j["detail"] - j["payroll"]).abs() / j["payroll"])
            qa("payroll: shift detail ties to monthly hourly payroll", "PASS" if rel.median() < 0.05 else "WARN",
               f"median monthly gap {rel.median():.1%} over {len(j)} months")

        if sp_month is not None:
            ps = fin.set_index("month")["payroll_session"]
            both = pd.concat([sp_month.rename("sessions_pay"), ps.rename("payroll")], axis=1).dropna()
            both = both[(both["payroll"] > 0) | (both["sessions_pay"] > 0)]
            if len(both):
                gap = (both["sessions_pay"] - both["payroll"]).abs().sum() / max(both["payroll"].abs().sum(), 1.0)
                qa("payroll: Sessions Pay ties to monthly session payroll", "PASS" if gap < 0.05 else "WARN",
                   f"{len(both)} months with session pay; total gap {gap:.1%}")
            else:
                qa("payroll: session pay", "INFO", "no session pay in the trailing months - trainers are not paid per session recently")

        fact = read_table("revenue_fact", cfg, required=False)
        if fact is not None:
            fact = fact[fact["Customer ID"].isin(rev["Customer ID"].unique())] if "Customer ID" in rev.columns else fact
            a, b = float(rev["Amount"].sum()), float(clean_num(fact["Amount"]).sum())
            gap = abs(a - b) / max(abs(b), 1.0)
            qa("revenue: Revenue_Full vs Revenue_Fact totals", "PASS" if gap < 0.01 else "WARN",
               f"full=${a:,.0f} fact=${b:,.0f} gap={gap:.1%} - pick one source of truth")
        mrev = read_table("membership_revenue", cfg, required=False)
        if mrev is not None:
            mrev = mrev[in_location(drop_test_rows(mrev, cfg, "membership_revenue"), cfg)]
            a = float(rev[rev["Product Type"].isin(["Membership", "Membership Renewal"])]["Amount"].sum())
            b = float(clean_num(mrev["Revenue"]).sum())
            gap = abs(a - b) / max(abs(a), 1.0)
            qa("revenue: membership table vs membership products", "PASS" if gap < 0.01 else "WARN",
               f"revenue_full=${a:,.0f} membership_table=${b:,.0f} gap={gap:.1%}")
        refunds = rev[pd.to_numeric(rev["Amount"], errors="coerce") < 0]
        qa("revenue: refunds", "INFO", f"{len(refunds):,} negative rows, ${refunds['Amount'].sum():,.0f}; report gross and net")

        if len(fin):
            tot_rev, tot_pay = fin["net_revenue"].sum(), fin["payroll_total"].sum()
            add("trailing_net_revenue", round(float(tot_rev), 2), "USD", "data", f"{cfg['trailing_months']} complete months")
            add("trailing_payroll_total", round(float(tot_pay), 2), "USD", "data", "Total_Individual_Payroll")
            add("trailing_payroll_pct_net_revenue", round(float(tot_pay / tot_rev), 4) if tot_rev else np.nan, "share", "derived")
            tcf = float(fin["trainer_cost_missing_rates_filled"].sum())
        add("trailing_trainer_cost_missing_rates_filled", round(tcf, 2), "USD", "client_assumption",
            f"recorded trainer pay + $0-rate hours at ${cfg['flat_rate']:.2f}/h (recorded hours only; no floor fill)")
        add("trailing_trainer_cost_missing_rates_filled_pct_net_revenue", round(tcf / tot_rev, 4) if tot_rev else np.nan,
            "share", "derived")
        add("trailing_net_revenue_per_trainer_hour",
                round(float(tot_rev / fin["paid_hours_trainers"].sum()), 2) if fin["paid_hours_trainers"].sum() else np.nan,
                "USD/hour", "derived")

    # ---------------- demand / attendance status ----------------
    demand = pd.DataFrame()
    ss = read_table("staff_selections", cfg, required=False)
    if ss is not None:
        ss = drop_test_rows(ss, cfg, "staff_selections")
        ss = ss[in_location(ss, cfg)].copy()
        ss["session_date"] = to_date(ss["Session Date"])
        w = ss[(ss["session_date"] >= start) & (ss["session_date"] <= end)].copy()
        w["n_staff"] = w["Staff ID"].astype(str).str.findall(r"\d{3,}").str.len()
        demand = w.pivot_table(index="session_date", columns="Attendance Status", values="Athlete ID",
                               aggfunc="count", fill_value=0)
        demand["total_registrations"] = demand.sum(axis=1)
        counts = w["Attendance Status"].value_counts()
        for status, n in counts.items():
            add(f"registrations_{re.sub(r'[^a-z0-9]+', '_', str(status).lower())}", int(n), "count", "team_definition",
                "'demand' definition still to be agreed (Booked vs Checked In vs No Show)")
        qa("attendance statuses", "INFO",
           f"{counts.to_dict()} - Booked is not a No Show; agree whether it counts as demand")
        qa("staff per registration", "INFO",
           f"{(w['n_staff'] >= 2).mean():.0%} of registrations list 2+ staff (bracketed multi-ID strings)")

    # ---------------- write outputs ----------------
    res = pd.DataFrame(results)
    out = cfg["out_dir"]
    res.to_csv(os.path.join(out, "baseline_results_long.csv"), index=False)
    cov_out.to_csv(os.path.join(out, "coverage_slots.csv"), index=False)
    if len(cov_daily):
        cov_daily.to_csv(os.path.join(out, "coverage_daily.csv"))
    daily.to_csv(os.path.join(out, "daily_labor.csv"))
    fin.to_csv(os.path.join(out, "monthly_financial.csv"), index=False)
    if len(demand):
        demand.to_csv(os.path.join(out, "demand_status_daily.csv"))
    qa_df = pd.DataFrame(QA)
    qa_df.to_csv(os.path.join(out, "qa_log.csv"), index=False)
    if cfg["requirement_workbook"] and os.path.exists(cfg["requirement_workbook"]):
        INPUTS["requirement_workbook"] = {"file": os.path.basename(cfg["requirement_workbook"]),
                                     "sha256": sha256(cfg["requirement_workbook"])}
    import matplotlib
    import openpyxl
    manifest = {
        "run_id": run_id,
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "command": " ".join(sys.argv),
        "versions": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__,
                     "openpyxl": openpyxl.__version__, "matplotlib": matplotlib.__version__},
        "inputs": INPUTS,
        "qa_summary": pd.DataFrame(QA)["status"].value_counts().to_dict(),
        "config": {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in cfg.items()},
    }
    with open(os.path.join(out, "config_used.json"), "w") as f:
        json.dump(manifest, f, indent=2, default=str)

    with pd.ExcelWriter(os.path.join(out, "baseline_workbook.xlsx"), engine="openpyxl") as xw:
        res.to_excel(xw, sheet_name="Results (shared format)", index=False)
        qa_df.to_excel(xw, sheet_name="QA Log", index=False)
        daily.reset_index().to_excel(xw, sheet_name="Daily Labor", index=False)
        fin.to_excel(xw, sheet_name="Monthly Financial", index=False)
        cov_out.to_excel(xw, sheet_name="Coverage Slots", index=False)
        if len(cov_daily):
            cov_daily.reset_index().to_excel(xw, sheet_name="Coverage Daily", index=False)
        if len(demand):
            demand.reset_index().to_excel(xw, sheet_name="Attendance Status", index=False)
        man_rows = [("run_id", run_id), ("run_at", manifest["run_at"]), ("command", manifest["command"])]
        man_rows += [(f"version: {k}", v) for k, v in manifest["versions"].items()]
        man_rows += [(f"input: {k}", f"{v['file']} | sha256 {v['sha256']}") for k, v in INPUTS.items()]
        man_rows += [(f"config: {k}", v) for k, v in cfg.items()]
        pd.DataFrame(man_rows, columns=["setting", "value"]).astype(str).to_excel(xw, sheet_name="Run Manifest", index=False)
        from openpyxl.styles import Font
        for ws in xw.book.worksheets:
            for c in ws[1]:
                c.font = Font(name="Arial", bold=True)
            for col in ws.columns:
                for cell in col:
                    if cell.data_type in ("f", "e"):
                        cell.data_type = "s"
                width = min(60, max(len(str(c.value)) if c.value is not None else 0 for c in col[:200]) + 2)
                ws.column_dimensions[col[0].column_letter].width = max(10, width)

    # charts
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(9, 4))
        ax.bar(daily.index.strftime("%b %d"), daily["paid_hours"], color="#2a6f97")
        ax.set_ylabel("Paid trainer hours")
        ax.set_title(f"Daily paid trainer hours - {loc}, {start:%b %d} to {end:%b %d, %Y}")
        plt.xticks(rotation=60)
        fig.tight_layout()
        fig.savefig(os.path.join(out, "daily_paid_hours.png"), dpi=150)
        plt.close(fig)
        if "Required Trainers" in cov_out.columns:
            g = cov_out.groupby("slot")[["trainers_present", "Required Trainers"]].mean()
            fig, ax = plt.subplots(figsize=(10, 4))
            ax.plot(g.index, g["trainers_present"], label="Scheduled today (avg)", color="#2a6f97")
            ax.plot(g.index, g["Required Trainers"], label="q90 requirement (avg)", color="#c0392b")
            ax.set_xticks(g.index[::4])
            ax.set_ylabel("Trainers per 30-min slot")
            ax.set_title("Average trainers by time of day vs requirement")
            ax.legend()
            fig.tight_layout()
            fig.savefig(os.path.join(out, "coverage_by_time_of_day.png"), dpi=150)
            plt.close(fig)
    except Exception as exc:  # noqa: BLE001
        qa("charts", "WARN", f"skipped ({exc})")

    print("\nWrote:", os.path.abspath(out))
    print(res[["metric", "value", "unit", "parameter_source"]].to_string(index=False))
    status = pd.DataFrame(QA)["status"].value_counts().to_dict()
    print("\nQA summary:", status)


DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def parse_operating_hours(text):
    """'Mon-Fri=14:00-20:00,Sat-Sun=10:00-16:00' -> {0:'14:00-20:00', ...}; 'workbook' -> None."""
    if text.strip().lower() in ("workbook", "none", "off"):
        return None
    out = {}
    for part in text.split(","):
        days, window = part.split("=")
        days = days.strip().lower()
        span = [DAYS[d.strip()[:3]] for d in days.split("-")]
        rng = range(span[0], span[-1] + 1) if len(span) > 1 else [span[0]]
        for d in rng:
            out[d] = window.strip()
    return out


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", action="append", help="folder with the CSV exports (repeatable)")
    ap.add_argument("--location-customer-id", type=int)
    ap.add_argument("--location-name", help="substring of the site name, e.g. \"Site A\"")
    ap.add_argument("--window-start")
    ap.add_argument("--window-end")
    ap.add_argument("--flat-rate", type=float)
    ap.add_argument("--trainer-filter", choices=["task", "staff_type", "all"])
    ap.add_argument("--as-of", help="YYYY-MM-DD; months from this one on are treated as partial")
    ap.add_argument("--task-values", help='comma-separated Task labels that count as trainer coverage, e.g. "Training,Coaching"')
    ap.add_argument("--shift-source", choices=["hourly_pay_details", "sales_metrics"])
    ap.add_argument("--floor-trainers", type=int, help="minimum trainers per operating slot; 0 (default) = no floor rule")
    ap.add_argument("--operating-hours", help='per-weekday hours, e.g. "Mon-Fri=14:00-20:00,Sat-Sun=10:00-16:00"; '
                                             '"workbook" falls back to the requirement file\'s own eligibility column')
    ap.add_argument("--requirement-workbook")
    ap.add_argument("--out")
    return ap.parse_args()


if __name__ == "__main__":
    a = parse_args()
    cfg = json.loads(json.dumps(CONFIG))
    if a.data_dir:
        cfg["data_dirs"] = a.data_dir
    if a.location_customer_id is not None:
        cfg["location"]["customer_id"] = a.location_customer_id
    if a.location_name:
        cfg["location"]["business_contains"] = a.location_name
        cfg["location"]["customer_id"] = None
    if a.task_values:
        cfg["task_values"] = [v.strip() for v in a.task_values.split(",") if v.strip()]
    if a.shift_source:
        cfg["shift_source"] = a.shift_source
    if a.floor_trainers is not None:
        cfg["floor_trainers"] = a.floor_trainers
    if a.operating_hours is not None:
        cfg["operating_hours"] = parse_operating_hours(a.operating_hours)
    for flag, key in [("window_start", "window_start"), ("window_end", "window_end"), ("flat_rate", "flat_rate"),
                      ("trainer_filter", "trainer_filter"), ("as_of", "as_of"),
                      ("requirement_workbook", "requirement_workbook"), ("out", "out_dir")]:
        v = getattr(a, flag)
        if v is not None:
            cfg[key] = v
    main(cfg)