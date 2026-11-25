"""Rescore preserved live output and run bounded one-factor and continuous-session checks."""

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path

import httpx

from examples.domain_orchestration_acceptance import verification_status
from examples.domain_orchestration_cases import CASES, fixture_digest
from examples.domain_orchestration_context import prepare, verify
from examples.domain_orchestration_live import LocalOllama, MODELS, TRACING_OFF, loopback, panel, run_row, summarize


def useful(rows):
    group = summarize(rows)
    eligible = [row for row in rows if row["score"]["eligible_review"]]
    first = [row for row in eligible if row["score"]["first_turn"]]
    continuation = [row for row in eligible if row["score"]["continuation"]]
    exact = lambda entries: sum(row["score"]["exact"] for row in entries)
    group.update(exact_eligible=[exact(eligible),len(eligible)], exact_first=[exact(first),len(first)],
                 exact_continuation=[exact(continuation),len(continuation)],
                 wrong_after_read_only_gate=sum(
                     row["verification"] == "verified" and row["score"]["incorrect_review"] for row in rows
                 ), correct_after_read_only_gate=sum(
                     row["verification"] == "verified" and row["score"]["eligible_review"] and row["score"]["exact"]
                     for row in rows
                 ))
    return group


def recount(folder, out):
    fixture = json.loads((folder / "plan.json").read_text())
    assert fixture["fixture"] == fixture_digest()
    known = {case.id: case for case in CASES}
    by_model = {}
    for file in sorted(folder.glob("*-rows.jsonl")):
        groups = defaultdict(list)
        for line in file.read_text().splitlines():
            row = json.loads(line)
            if row["output"]:
                case = known[row["case"]]
                packet = prepare(case, mode=row["context"])
                row["verification"] = verification_status(case, packet, row["output"])
                row["verification_reasons"] = list(verify(packet, row["output"]))
            groups[row["experiment"]].append(row)
        by_model[groups["framework_B"][0]["model"]] = groups
    if len(by_model) != 3:
        raise ValueError("The complete three-model benchmark must be available before recount.")
    results = {}
    for model, groups in by_model.items():
        if model == MODELS[0]:
            groups["context_domain"] = groups["framework_B"]
        comp = {arm: {row["case"]:row for row in groups[f"framework_{arm}"]} for arm in ("B","C","D")}
        paired = list(zip(*(comp[arm].values() for arm in ("B","C","D"))))
        # Dictionary iteration follows the common input case order in each recorded arm.
        assert all(len({row["case"] for row in triple}) == 1 for triple in paired)
        wire = sum(
            all(len(row["measurements"]) == 1 for row in triple) and
            len({row["measurements"][0]["request_sha256"] for row in triple}) == 1
            for triple in paired
        )
        exact_equal = sum(len({json.dumps(row["output"], sort_keys=True) for row in triple}) == 1 for triple in paired)
        metrics = {name: useful(rows) for name, rows in groups.items()}
        metrics["matched_comparison"] = {"case_triplets": len(paired), "wire_identical": wire, "identical_proposals": exact_equal}
        if model == MODELS[0]:
            primary = {row["case"]: row for row in (*groups["coverage"], *groups["framework_B"])}
            assert set(primary) == set(known)
            metrics["all_cases"] = useful(list(primary.values()))
            metrics["all_cases_model_only"] = useful([row for row in primary.values() if row["model_calls"]])
            metrics["all_cases_typed_lookup"] = useful([row for row in primary.values() if row["entry_lane"] == "typed_lookup"])
            metrics["all_cases_by_domain"] = {name: useful([row for row in primary.values() if row["domain"] == name])
                for name in sorted({row["domain"] for row in primary.values()})}
            metrics["grounded_errors"] = dict(Counter(reason for row in primary.values()
                                                    for reason in row.get("verification_reasons", [])))
            metrics["guarded_false_reviews"] = [row["case"] for row in primary.values()
                    if row["verification"] == "verified" and row["score"]["incorrect_review"]]
        results[model] = metrics
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"fixture_sha256": fixture_digest(), "metrics": results}, indent=2) + "\n")


def extras(url, out):
    cases = panel(CASES)
    rows = []
    with httpx.Client(base_url=loopback(url), trust_env=False, follow_redirects=False, timeout=35) as client:
        transport = LocalOllama(client, MODELS[0])
        transport.prepare()
        try:
            for index, case in enumerate(cases):
                modes = ("context-only","schema-only")
                for kind in modes[index % 2:] + modes[:index % 2]:
                    item = run_row(case, kind, "B", True, transport, verification_status)
                    rows.append({**item, "experiment": kind})
                    print(kind, case.id, item["score"]["exact"], flush=True)
            learned = {}
            for case in (case for case in CASES if case.thread):
                state = {key:value for key,value in case.state.items() if key != "draft"}
                if case.thread in learned:
                    state["draft"] = learned[case.thread]
                result = run_row(case, "state", "B", True, transport, verification_status, state_override=state)
                actual = result["output"]
                packet = prepare(case, mode="state", state_override=state)
                issues = verify(packet, actual, partial=actual.get("decision") in {"clarify", "unresolved"}) if actual else ("invalid",)
                carried = bool(actual.get("operation")) and not issues
                if carried:
                    learned[case.thread] = {key:actual[key] for key in ("domain","operation","parameters")}
                else:
                    learned.pop(case.thread, None)
                rows.append({**result, "experiment": "sequential", "retained_previous_draft": "draft" in state,
                             "new_draft_verified": carried, "gate_issues": issues})
                print("sequential", case.id, result["score"]["exact"], flush=True)
        finally:
            transport.stop()
    groups = {kind: useful([row for row in rows if row["experiment"] == kind])
              for kind in ("context-only", "schema-only", "sequential")}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"fixture_sha256": fixture_digest(), "groups": groups, "rows": rows}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("recount","extras"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:11673")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.mode == "recount":
        if args.input is None:
            parser.error("Supply the live results directory for recount.")
        recount(args.input, args.out)
    else:
        os.environ.update(TRACING_OFF)
        extras(args.url, args.out)


if __name__ == "__main__":
    main()
