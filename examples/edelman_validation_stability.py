"""Describe the frozen multiday frontier and price additional concrete edit targets."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import mean, median

from examples import edelman_grand_robust_disruption as runner


FIXTURE = "fd14071ef16e12b5fa8f09d58166ca5daa2722030dc2058b9555fe2ffbe2b0bc"
TARGETS = (5, 10, 20)
SIMPLE = ("static", "greedy", "wage", "disruption", "allowance_0", "allowance_2", "allowance_5", "allowance_10")


def quantile(values, probability):
    ordered = sorted(values)
    index, fraction = divmod((len(ordered) - 1) * probability, 1)
    index = int(index)
    return ordered[index] + fraction * (ordered[min(index + 1, len(ordered) - 1)] - ordered[index])


def distribution(values):
    return {"count": len(values), "mean": mean(values),
            **{str(size): quantile(values, size / 100) for size in (0, 10, 25, 50, 75, 90, 100)}} if values else {"count": 0}


def paired(row, name):
    plan = row["policies"].get(name, {})
    wage = row["policies"]["wage"]
    metrics = {key: plan.get(key) for key in ("paid_cents", "changes", "uncovered_worker_hours")}
    result = {"case": row["id"], "roster": row["id"].split("-", 1)[0],
              "shock": row["id"].split("-", 1)[1], "workers": row["workers"],
              "shortage_authorized": row["shortage_authorized"], "hard_cap_cents": row["cap_cents"],
              "policy": name, "solver_status": plan.get("status", "not_applicable"),
              "independent_wage": row["cross_check"]["wage"], "independent_disruption": row["cross_check"]["disruption"],
              **metrics}
    if "paid_cents" in plan and "paid_cents" in wage:
        result.update(extra_cents=plan["paid_cents"] - wage["paid_cents"],
                      edits_avoided=wage["changes"] - plan["changes"],
                      extra_shortage_hours=plan["uncovered_worker_hours"] - wage["uncovered_worker_hours"])
    return result


def compare(rows):
    eligible = [row for row in rows if "extra_shortage_hours" in row]
    equal = [row for row in eligible if row["extra_shortage_hours"] == 0]
    return {"status": dict(Counter(row["solver_status"] for row in rows)), "pairs": len(eligible),
            "equal_coverage": len(equal), "shortage_hours": distribution([row["extra_shortage_hours"] for row in eligible]),
            "wage_cents": distribution([row["extra_cents"] for row in equal]),
            "edits_avoided": distribution([row["edits_avoided"] for row in equal]),
            "ten_edits_under_2500_cents": sum(row["edits_avoided"] >= 10 and row["extra_cents"] <= 2500 for row in equal),
            "fewer_edits_free": sum(row["edits_avoided"] > 0 and row["extra_cents"] == 0 for row in equal),
            "no_improvement": sum(row["edits_avoided"] <= 0 for row in equal)}


def cluster_intervals(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get("extra_shortage_hours") == 0:
            groups[row["roster"]].append(row)
    clusters = list(groups.values())
    rng = Random(31091)
    estimates = defaultdict(list)
    for _ in range(2000):
        sample = [row for group in rng.choices(clusters, k=len(clusters)) for row in group]
        for field in ("extra_cents", "edits_avoided"):
            estimates[field].append(median(row[field] for row in sample))
    return {field: [quantile(values, p) for p in (0.025, 0.975)] for field, values in estimates.items()}


def describe_groups(rows):
    boundaries = (("8-16", 8, 16), ("17-24", 17, 24), ("25-34", 25, 34))
    return {"shock": {kind: compare([row for row in rows if row["shock"] == kind]) for kind in runner.SHOCKS},
            "roster_size": {key: compare([row for row in rows if start <= row["workers"] <= end])
                            for key, start, end in boundaries},
            "coverage_policy": {name: compare([row for row in rows if row["shortage_authorized"] == allowed])
                                for name, allowed in (("strict", False), ("shortages_allowed", True))}}


def price_targets(receipts):
    fixtures = {case.name: case for case in runner.cases(zip(range(40, 52), runner.VARIANTS))}
    if set(fixtures) != {row["id"] for row in receipts}:
        raise ValueError("The receipt does not match the frozen roster cases.")
    for row in receipts:
        baseline = row["policies"]["wage"]
        if baseline["status"] != "optimal" or row["shortage_authorized"]:
            continue
        case = fixtures[row["id"]]
        inputs = runner.adaptive.production_inputs(case)
        for count in TARGETS:
            key = f"target_{count}"
            limit = baseline["changes"] - count
            if limit < 0:
                row["policies"][key] = {"status": "target_exceeds_original_edits"}
                continue
            result = runner.product(case, inputs, wages_first=True, edit_limit=limit)
            if result["status"] == "optimal":
                assert result["paid_cents"] >= baseline["paid_cents"] and result["uncovered_worker_hours"] == 0
            row["policies"][key] = result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    raw = args.receipt.read_bytes()
    source = json.loads(raw)
    if source.get("mode") != "held" or source["manifest_sha256"] != FIXTURE or len(source["receipts"]) != 108:
        raise ValueError("Use the complete frozen 108-case receipt.")
    receipts = source["receipts"]
    price_targets(receipts)
    options = (*SIMPLE, *(f"target_{count}" for count in TARGETS))
    records = {name: [paired(row, name) for row in receipts] for name in options}
    wage_ties = [(row["policies"]["wage"], row["independent"]["wage"]) for row in receipts
                 if row["cross_check"]["wage"] == "matched_optimal"]
    avoided = [other["changes"] - ours["changes"] for ours, other in wage_ties]
    assert all(value >= 0 for value in avoided)
    summary = {name: compare(rows) for name, rows in records.items()}
    summary["source"] = {"raw_sha256": sha256(raw).hexdigest(), "manifest_sha256": FIXTURE,
                         "cases": len(receipts), "rostering_clusters": 12,
                         "baseline_tie_break_edits_avoided": distribution(avoided),
                         "original_cross_check": source["summary"]["cross_check"]}
    summary["two_percent_subgroups"] = describe_groups(records["allowance_2"])
    summary["bootstrap_median_intervals"] = {name: cluster_intervals(records[name]) for name in ("allowance_2", "disruption")}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    columns = list(next(row for row in records["wage"] if "extra_cents" in row))
    with (args.out / "paired.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        writer.writerows(row for rows in records.values() for row in rows)


if __name__ == "__main__":
    main()
