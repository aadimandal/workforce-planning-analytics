"""Compare exact grounded retrieval with optional, constrained local explanation ordering."""

import argparse
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, StringConstraints

from examples.domain_orchestration_live import LocalOllama, MODELS, TRACING_OFF, distribution, loopback


DEFAULT = Path("outputs/local-evidence/domain-specialized-agent-orchestration")


class ExplanationSelection(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    evidence_ids: list[Annotated[str, StringConstraints(min_length=1, max_length=40)]]


@dataclass(frozen=True)
class ExplanationCase:
    key: str
    question: str
    facts: dict[str, str]
    deterministic_order: tuple[str, ...]
    exact_retrieval: bool = False


def money(cents: int) -> str:
    if type(cents) is not int:
        raise ValueError("Money must originate from exact integer-cent evidence.")
    return f"${Decimal(cents) / 100:,.2f}"


def cases_from_evidence(flagship, frontier):
    low, high = flagship["same_optimizer_pairs"]
    denied, funded = (pair["structured_result"] for pair in (low, high))
    inputs = low["normalized_inputs"]
    scope = funded["scope"]
    floor = denied["minimum_budget_cents"]
    wage_unit = funded["wages_cent_minutes"]
    if (not flagship["kind"].startswith("synthetic") or any(pair["structured_result"] != pair["conversation_result"]
          for pair in (low, high)) or denied["status"] != "infeasible" or funded["status"] != "completed"
            or inputs["coverage_policy"] != "require_full_coverage" or not inputs["budget_cents"] < floor
            or wage_unit != 60 * floor or funded["uncovered_worker_intervals"] != 0
            or scope["start"] != inputs["start_date"] or scope["location"] != inputs["location"]
            or scope["days"] != inputs["horizon_days"]):
        raise ValueError("The verified matched full-coverage studio receipt is required.")
    repair = flagship["named_repair"]
    previous, revised = repair["parent_wages_cents"], repair["repair_minimum_cents"]
    cancellation = sum(repair["authorized_cancel_pay_cents"])
    options = repair["repair_cases"]
    if (not repair["protected_release_required"] or not repair["workbook_reconciled"]
            or repair["unrelated_commitments_preserved"] < 1 or not 0 < cancellation <= revised
            or not options or any(row["wages_cents"] != revised or row["uncovered_worker_intervals"] != 0
                                  for row in options.values())):
        raise ValueError("The verified named repair and release receipt is required.")
    stats = frontier["summary"]
    tested, improved, avoided = (stats["allowances"]["2"][key] for key in ("cases", "fewer_edits", "median_edits_avoided"))
    median_cost = Decimal(str(stats["allowances"]["2"]["median_wage_increase_usd"]))
    if not 0 < improved <= tested == stats["feasible_instances"] <= stats["independent_cases"] or median_cost < 0:
        raise ValueError("The verified bounded frontier summary is required.")

    planning = {
        "wage_floor": f"The verified minimum wage budget is {money(floor)}.",
        "wage_gap": f"The {money(inputs['budget_cents'])} cap is {money(floor - inputs['budget_cents'])} below that minimum.",
        "same_scope": f"That minimum requires full coverage at {scope['location']} for {scope['start']} through {scope['end']}.",
        "funded_coverage": "At the minimum, the verified proposal leaves zero uncovered worker intervals.",
        "matched_entry": "The structured and conversational entry paths produced the same results.",
    }
    named = {
        "exact_release": "Availability approval does not release protected commitments. A manager must separately authorize each exact release and its pay.",
        "cancellation_pay": f"The manager-confirmed cancellation pay totals {money(cancellation)}.",
        "intact_commitment": f"The repair retained {repair['unrelated_commitments_preserved']} unrelated protected commitment.",
        "repair_floor": f"The verified full-coverage repair minimum is {money(revised)}.",
        "planned_wages": f"The previous roster modeled {money(previous)}. The repair increases modeled wages by {money(revised - previous)}.",
        "no_double_count": f"The repair minimum already includes the {money(cancellation)} cancellation pay.",
        "shared_objectives": "The tested lowest-wage and minimum-disruption paths attained the same modeled wages and full coverage on this fixture.",
    }
    tradeoff = {
        "tested_scope": f"The 2% wage-allowance comparison includes {tested} feasible synthetic cases.",
        "improved_edits": f"The allowance reduced assignment edits in {improved} of those cases.",
        "effect_size": f"The reported medians were {avoided} edits avoided and ${median_cost:.2f} more in modeled wages.",
        "evidence_limit": "These are conditional synthetic wage and disruption results. They do not measure payroll savings in an operating business.",
        "oracle": f"Independent enumeration checked {stats['total_points']} frontier points across the full fixture suite.",
    }
    return [
        ExplanationCase("exact-wage-floor", "What is the minimum required wage budget?", planning, ("wage_floor",), True),
        ExplanationCase("exact-pay", "How much cancellation pay was confirmed?", named, ("cancellation_pay",), True),
        ExplanationCase("explain-infeasibility", "Why did the cap fail and how much extra would keep every requirement?",
                        planning, ("wage_gap", "wage_floor", "same_scope")),
        ExplanationCase("explain-commitments", "What must the manager separately authorize, what was the pay, and which other commitment changed?",
                        named, ("exact_release", "cancellation_pay", "intact_commitment")),
        ExplanationCase("explain-repair-cost", "How much more is the full-coverage repair than the prior roster? Should I add cancellation pay to that total?",
                        named, ("repair_floor", "planned_wages", "no_double_count")),
        ExplanationCase("explain-frontier", "What did the 2% allowance buy in these cases, and can that be called observed payroll savings?",
                        tradeoff, ("tested_scope", "improved_edits", "effect_size", "evidence_limit")),
    ]


def select(case, transport=None):
    """Render only the complete set of applicable authoritative facts."""
    ids = case.deterministic_order
    mode, issue = "deterministic", None
    candidate = None
    if transport is not None and not case.exact_retrieval:
        prompt = (
            "Order the shortest complete answer to the question using evidence IDs only.\n"
            "Select every fact needed to answer the question, including the assumptions that bound the result.\n"
            "Leave unrelated facts out. Return only a JSON object with evidence_ids.\n"
            f"Question: {case.question}\nCandidate evidence: {json.dumps(case.facts, ensure_ascii=False)}"
        )
        try:
            candidate = transport(prompt, ExplanationSelection.model_json_schema())
            chosen = tuple(ExplanationSelection.model_validate(candidate).evidence_ids)
            if len(chosen) != len(set(chosen)):
                raise ValueError("Duplicate evidence ID.")
            if not set(chosen) <= case.facts.keys():
                raise ValueError("Unknown evidence ID.")
            if set(chosen) != set(ids):
                raise ValueError("Incomplete or inapplicable facts or assumptions.")
            ids, mode = chosen, "verified_model_order"
        except (ValueError, TypeError, httpx.HTTPError) as error:
            mode, issue = "deterministic_fallback", str(error)
    return {"case": case.key, "mode": mode, "candidate": candidate, "ids": list(ids),
            "answer": " ".join(case.facts[key] for key in ids), "reason": issue}


def load(path):
    raw = path.read_bytes()
    return json.loads(raw), sha256(raw).hexdigest()


def compare(cases, models, url):
    deterministic = [select(case) for case in cases]
    for entry in deterministic:
        entry["model_calls"] = 0
    report = {"deterministic": deterministic, "models": {}}
    if not models:
        return report
    os.environ.update(TRACING_OFF)
    with httpx.Client(base_url=loopback(url), trust_env=False, follow_redirects=False, timeout=30) as client:
        for model in models:
            transport = LocalOllama(client, model)
            host = transport.prepare()
            rows = []
            try:
                for case in cases:
                    first = len(transport.observations)
                    t0 = perf_counter()
                    entry = select(case, transport)
                    calls = transport.observations[first:]
                    entry.update(calls=calls, elapsed_ms=round(1000 * (perf_counter() - t0), 3))
                    entry["same_order_as_deterministic"] = entry["ids"] == list(case.deterministic_order)
                    rows.append(entry)
            finally:
                host["resident_model_report"] = transport.stop()
            requests = [call for entry in rows for call in entry["calls"]]
            report["models"][model] = {"host": host, "cases": rows,
                "results_by_mode": dict(Counter(entry["mode"] for entry in rows)),
                "scored_model_calls": len(requests),
                "latency_ms": distribution([entry["elapsed_ms"] for entry in rows if entry["calls"]]),
                "actual_input_tokens": distribution([call["prompt_eval_count"] for call in requests if "prompt_eval_count" in call]),
                "actual_output_tokens": distribution([call["eval_count"] for call in requests if "eval_count" in call])}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flagship", type=Path, default=DEFAULT / "flagship.json")
    parser.add_argument("--frontier", type=Path, default=DEFAULT / "frontier.json")
    parser.add_argument("--out", type=Path, default=DEFAULT / "explanation.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--deterministic-only", action="store_true")
    args = parser.parse_args()
    flagship, flagship_hash = load(args.flagship)
    frontier, frontier_hash = load(args.frontier)
    study = compare(cases_from_evidence(flagship, frontier), () if args.deterministic_only else args.models, args.base_url)
    study["source_sha256"] = {"flagship": flagship_hash, "frontier": frontier_hash}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(study, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
