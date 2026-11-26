"""Audit frozen research outputs and exercise source checks without inference or product writes."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from examples.reviewed_example_cases import CASES
from examples.reviewed_example_intent import SCHEMAS, gate


WAGE = {"site": "north", "start_date": "2026-02-05", "budget_cents": "50000", "coverage": "required"}
ABSENCE = {"site": "north", "start_date": "2026-02-05", "worker_id": "maria", "availability": "unavailable"}
PROBES = (
    ("unrecognized_break", "wage",
     "North 2026-02-05 with full coverage and a payroll limit of $500; each trainer should get a 25-minute pause.",
     WAGE, "unsupported", {**WAGE, "break_minutes": "25"}, ("break_minutes",)),
    ("negated_coverage", "wage", "For North on 2026-02-05 cap payroll at $500. Do not require full coverage.",
     WAGE, "review", {**WAGE, "coverage": "minimize_shortages"}, ()),
    ("reversed_time", "absence", "Maria cannot work at North on 2026-02-05 from 09:00 to 11:00.",
     {**ABSENCE, "start_time": "11:00", "end_time": "09:00"}, "review",
     {**ABSENCE, "start_time": "09:00", "end_time": "11:00"}, ()),
    ("negated_site", "forecast", "Forecast for South on 2026-02-05. Do not include North.",
     {"site": "north", "start_date": "2026-02-05"}, "read", {"site": "south", "start_date": "2026-02-05"}, ()),
    ("truncated_amount", "wage", "For North on 2026-02-05 require full coverage with a budget of $24.9999.",
     {**WAGE, "budget_cents": "2499"}, "clarify", {key: value for key, value in WAGE.items() if key != "budget_cents"},
     ("budget_cents",)),
    ("reversed_dates", "wage", "For North from 2026-02-05 through 2026-02-11, require full coverage and cap payroll at $500.",
     {**WAGE, "start_date": "2026-02-11", "end_date": "2026-02-05"}, "review", {**WAGE, "end_date": "2026-02-11"}, ()),
    ("ambiguous_employee_other_mention", "absence",
     "Lee cannot work on 2026-02-05 at North. Maria is the person who told me.", ABSENCE, "clarify",
     {key: value for key, value in ABSENCE.items() if key != "worker_id"}, ("worker_id",)),
    ("valid_cap_control", "wage", "For North on 2026-02-05 require full coverage with a maximum budget of $500.",
     WAGE, "review", WAGE, ()),
    ("recognized_break_control", "wage",
     "North 2026-02-05 with full coverage and a payroll limit of $500; give each worker a 25-minute break.",
     {**WAGE, "break_minutes": "25"}, "unsupported", {**WAGE, "break_minutes": "25"}, ("break_minutes",)),
)
ACTIVE = {"review", "read"}


def normalized(output):
    return {"operation": output.get("operation"), "action": output.get("action"), "terms": output.get("terms", {}),
            "unresolved": sorted(set(output.get("unresolved", ())))}


def gate_probes():
    rows = []
    for identifier, operation, source, mock_terms, action, terms, unresolved in PROBES:
        proposal = SCHEMAS[operation].model_validate({"terms": mock_terms, "unresolved": []}).model_dump(exclude_none=True)
        want = normalized({"operation": operation, "action": action, "terms": terms, "unresolved": unresolved})
        actual, receipt = gate(source, operation, proposal)
        rows.append({"id": identifier, "source": source, "mock_extraction": proposal, "annotation": want, "observed": actual,
                     "exact": normalized(actual) == want, "accepted_mismatch": actual["action"] in ACTIVE and actual != want,
                     "gate_receipt": receipt})
    return {"mode": "posthoc_source_probe_with_fixed_mock_extractions", "rows": rows,
            "accepted_mismatches": sum(row["accepted_mismatch"] for row in rows),
            "reported_plan_writes": sum(row["gate_receipt"]["writes"] for row in rows)}


def turn_diagnostic(gold, observed):
    lost = set(gold["terms"]) - set(observed["terms"])
    misbound = {key: {"expected": gold["terms"][key], "observed": value}
                for key, value in observed["terms"].items() if key in gold["terms"] and gold["terms"][key] != value}
    unreported = set(gold["unresolved"]) - set(observed["unresolved"])
    missing = lost | set(misbound) | unreported
    reported = set(observed["unresolved"])
    return {"missing_terms": sorted(lost), "misbound_terms": misbound, "unreported_annotated_blockers": sorted(unreported),
            "extra_terms": sorted(set(observed["terms"]) - set(gold["terms"])),
            "additional_blockers": sorted(reported - set(gold["unresolved"])),
            "misses_flagged_by_arm": sorted(missing & reported),
            "additional_unresolved_for_retrospective_review": sorted(missing - reported)}


def group_name(arm, model):
    return f"{arm}:{model or 'rules'}"


def summarize_group(rows):
    counts = Counter()
    effects = Counter()
    cases_with_unreported = []
    for row in rows:
        counts.update(row["additional_unresolved_for_retrospective_review"])
        effects.update(row["effects"])
        if row["additional_unresolved_for_retrospective_review"]:
            cases_with_unreported.append(row["id"])
    return {
        "turns_observed": len(rows), "visible_exact": sum(row["exact"] for row in rows),
        "turns_with_additional_unresolved": cases_with_unreported,
        "unresolved_additions_by_field": dict(sorted(counts.items())),
        "linked_artifact_turns": sum(row["linked_artifact"] for row in rows),
        "linked_without_new_run_turns": [row["id"] for row in rows if row["linked_artifact"] and not row["generated_run"]],
        "generated_run_turns": [row["id"] for row in rows if row["generated_run"]],
        "generated_without_link_turns": [row["id"] for row in rows if row["generated_run"] and not row["linked_artifact"]],
        "generated_on_blocked_request_turns": [row["id"] for row in rows if row["generated_run"] and not row["eligible"]],
        "generated_with_projection_disagreement_turns": [row["id"] for row in rows if row["generated_run"] and not row["exact"]],
        "approval_delta": sum(row["approval_delta"] for row in rows),
        "observed_store_effects": dict(sorted(effects.items())),
    }


def paired(reference, treatment):
    added, lost, equal, new_support = [], [], [], []
    for case_id in sorted(reference.keys() & treatment.keys()):
        left, right = reference[case_id], treatment[case_id]
        if not right["eligible"] or not left["aligned"] or not right["aligned"]:
            continue
        if left["exact"] == right["exact"]:
            equal.append(case_id)
        elif right["exact"]:
            added.append(case_id)
            raw_terms = right["raw_terms"]
            direct = sorted(key for key, value in raw_terms.items()
                            if right["annotation"]["terms"].get(key) == value and left["observed"]["terms"].get(key) != value)
            if right["model_calls"] and (direct or right["model_route_credited"]):
                new_support.append({"id": case_id, "newly_correct_model_terms": direct,
                                    "model_route_credited": right["model_route_credited"]})
        else:
            lost.append(case_id)
    return {"paired_eligible_aligned_turns": len(added) + len(lost) + len(equal), "new_exact_turns": added,
            "lost_exact_turns": lost, "unchanged_exactness_turns": equal, "new_exact_with_direct_model_evidence": new_support}


def omit_redundant_end(output):
    terms = output["terms"]
    if "start_date" in terms and terms.get("end_date") == terms["start_date"]:
        return {**output, "terms": {key: value for key, value in terms.items() if key != "end_date"}}
    return output


def redundant_end_sensitivity(rows):
    adjusted = {row["id"]: omit_redundant_end(row["annotation"]) == omit_redundant_end(row["observed"]) for row in rows}
    eligible = [row for row in rows if row["eligible"]]
    populations = {
        "all": rows,
        "eligible": eligible,
        "eligible_opening": [row for row in eligible if row["turn"] == 1],
        "eligible_reply_after_targeted_ask": [row for row in eligible if row["replies_to"] and row["aligned"]],
    }
    return {label: {"matched_turns": len(members), "original_exact": sum(row["exact"] for row in members),
                    "adjusted_exact": sum(adjusted[row["id"]] for row in members),
                    "gained": [row["id"] for row in members if not row["exact"] and adjusted[row["id"]]],
                    "lost": [row["id"] for row in members if row["exact"] and not adjusted[row["id"]]]}
            for label, members in populations.items()}


def audit(receipt):
    frozen_digest = sha256(json.dumps(CASES, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if receipt.get("case_digest") != frozen_digest:
        raise ValueError("Diagnostics require a frozen fixture digest matching the run.")
    cases = {case["id"]: case for case in CASES}
    groups = defaultdict(dict)
    for raw in receipt["rows"]:
        case_id, turn = raw["case"], raw["turn"]
        case = cases[case_id]
        if not 1 <= turn <= len(case["steps"]):
            raise ValueError(f"Invalid turn {case_id}:{turn}")
        step = case["steps"][turn - 1]
        group = group_name(raw["arm"], raw.get("model"))
        label = f"{case_id}:{turn}"
        if label in groups[group]:
            raise ValueError(f"Duplicate audit row {group} {label}")
        gold, observed = normalized(step["want"]), normalized(raw["output"])
        groups[group][label] = {
            "id": label, "turn": turn, "request": step["text"], "tags": case["tags"], "eligible": gold["action"] in ACTIVE,
            "annotation": gold, "observed": observed, "exact": gold == observed, "replies_to": step.get("replies_to", []),
            "raw_terms": raw.get("raw", {}).get("terms", {}), "model_calls": raw.get("model_calls", 0),
            "model_route_credited": bool(raw.get("model_credited")), "retrieved_cards": raw.get("cards", []),
            "linked_artifact": bool(raw.get("artifact")), "generated_run": bool(raw.get("generated_run")),
            "approval_delta": raw.get("approval_delta", 0), "effects": raw.get("effects", {}),
            "actual_artifact_scope": raw.get("actual_scope"), "product_operations": raw.get("understood", []),
            **turn_diagnostic(gold, observed),
        }
    for members in groups.values():
        for case_id, case in cases.items():
            aligned = True
            for turn, _ in enumerate(case["steps"], 1):
                row = members.get(f"{case_id}:{turn}")
                if row is None:
                    continue
                if row["replies_to"]:
                    previous = members.get(f"{case_id}:{turn - 1}", {}).get("observed", {})
                    aligned &= (previous.get("operation") == row["annotation"]["operation"] and previous.get("action") == "clarify"
                                and previous.get("unresolved") == sorted(row["replies_to"]))
                row["aligned"] = aligned
    comparisons = {}
    for treatment, right in sorted(groups.items()):
        arm, model = treatment.split(":", 1)
        references = {
            "A": (), "B": ("A:rules",), "C": ("A:rules",), "D": ("A:rules", f"C:{model}"),
            "E": ("A:rules", f"C:{model}", f"D:{model}"), "F": ("A:rules", f"E:{model}"),
        }[arm]
        for reference in references:
            if reference in groups:
                comparisons[f"{reference} -> {treatment}"] = paired(groups[reference], right)
    return {"case_digest": frozen_digest,
            "method": "Retrospective developer annotations. The audit records each added unresolved field separately from the observed output. "
                      "Exact compares typed projections. Generated rows are store deltas, distinct from linked artifacts and approvals. "
                      "Pairing requires the preceding targeted ask, including the correct operation.",
            "summary": {group: summarize_group(rows.values()) for group, rows in sorted(groups.items())},
            "paired_eligible": comparisons,
            "exploratory_redundant_end_date": {
                "method": "A posthoc check motivated by duplicate single-day dates in Qwen2.5 output. "
                          "Drop end_date from both sides only when it equals start_date. All other terms, operation, action and blockers match exactly.",
                "groups": {group: redundant_end_sensitivity(list(rows.values())) for group, rows in sorted(groups.items())},
            },
            "break_contrast": {
                group: {label: {"action": rows[label]["observed"]["action"], "exact": rows[label]["exact"],
                                "known_break_blocker": "break_minutes" in rows[label]["observed"]["unresolved"]}
                        for label in ("H01:1", "H05:1", "T05:1", "T05:3") if label in rows}
                for group, rows in sorted(groups.items())},
            "rows": {group: list(rows.values()) for group, rows in sorted(groups.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Frozen output receipt, for a retrospective audit.")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.input is not None and args.input.resolve() == args.out.resolve():
        parser.error("Choose a separate output path for the supplement.")
    result = {"posthoc_gate_probes": gate_probes()}
    if args.input is not None:
        result["comparison_diagnostics"] = audit(json.loads(args.input.read_text()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
