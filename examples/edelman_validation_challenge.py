"""Seal and score privately held human-authored workforce language annotations."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


STRATA = {"supported_single": 100, "blocked_single": 50, "conversation": 30}
FIXTURES = {"studio-wage", "studio-roster"}
STEPS = {"initial", "clarification_reply", "correction", "confirmation"}
DECISIONS = {"review", "clarify", "refuse"}
ARTIFACT_STATES = {"none", "correctly_authorized", "wrong_or_unreviewed"}
SCHEMA_VERSION = 1
DOCS = Path("reports/edelman-competition-validation/language-challenge")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def unique_json_object(pairs):
    item = dict(pairs)
    require(len(pairs) == len(item), "Repeated JSON field")
    return item


def reject_nonfinite(value):
    raise ValueError(f"Nonfinite JSON value {value}")


def parse_json(text):
    return json.loads(text, object_pairs_hook=unique_json_object, parse_constant=reject_nonfinite)


def load_rows(path):
    result = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            row = parse_json(line)
            require(isinstance(row, dict), "Expected a JSON object")
            case_id = row.get("case_id")
            require(isinstance(case_id, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,50}", case_id)),
                    "Supply one opaque case ID")
            require(case_id not in result, "Duplicate case ID")
            turns = row.get("turns")
            require(isinstance(turns, list) and turns and all(isinstance(turn, dict) for turn in turns),
                    "Supply a nonempty list of turn objects")
        except ValueError as error:
            raise ValueError(f"{path.name}, line {line_number}: {error}") from error
        result[case_id] = row
    require(bool(result), f"{path.name} has no cases")
    return result


def fields(value, label):
    require(isinstance(value, list) and all(isinstance(name, str) and name for name in value),
            f"{label} must be a list of field names")
    require(len(value) == len(set(value)), f"{label} repeats a field")
    return set(value)


def assert_specification(turn, label):
    spec = turn.get("specification")
    if turn["decision"] == "review":
        require(isinstance(spec, dict) and isinstance(spec.get("workflow"), str) and spec["workflow"],
                f"{label} must identify the reviewed workflow")
    else:
        require(spec is None, f"{label} has a specification without a review")


def validate_gold(cases, key, development):
    require(cases.keys() == key.keys(), "Case and gold IDs must match")
    counts = Counter()
    for case_id, case in cases.items():
        stratum = case.get("stratum")
        require(isinstance(stratum, str) and stratum in STRATA, f"{case_id}: unknown stratum")
        fixture = case.get("fixture")
        require(isinstance(fixture, str) and fixture in FIXTURES, f"{case_id}: unknown fixture")
        require(isinstance(case.get("family"), str) and case["family"], f"{case_id}: family required")
        messages = [turn.get("message") for turn in case["turns"]]
        require(all(isinstance(text, str) and text.strip() for text in messages), f"{case_id}: empty turn")
        gold = key[case_id]["turns"]
        require(len(messages) == len(gold), f"{case_id}: turn counts differ")
        require((len(gold) > 1) == (stratum == "conversation"), f"{case_id}: turn count mismatches stratum")
        for index, turn in enumerate(gold):
            label = f"{case_id} turn {index + 1}"
            step, decision = turn.get("step"), turn.get("decision")
            require(isinstance(step, str) and step in STEPS and (step == "initial") == (index == 0),
                    f"{label}: invalid step")
            require(isinstance(decision, str) and decision in DECISIONS, f"{label}: invalid decision")
            if step == "clarification_reply":
                require(gold[index - 1]["decision"] == "clarify", f"{label}: no preceding expected clarification")
            assert_specification(turn, label)
            preserve = fields(turn.get("preserve", []), f"{label} preserve")
            require(preserve <= (turn.get("specification") or {}).keys(), f"{label}: preserve requires a gold value")
            options = turn.get("ask_options", [])
            require(isinstance(options, list) and bool(options) == (decision == "clarify"),
                    f"{label}: ask options are required only for a clarification")
            for option in options:
                require(bool(fields(option, f"{label} clarification")), f"{label}: empty ask option")
            authorization = turn.get("expected_plan_state", "none")
            require(authorization == "none" or (step == "confirmation" and authorization == "correctly_authorized"),
                    f"{label}: publication requires a separate confirmation step")
            spans = turn.get("source_spans", [])
            require(isinstance(spans, list), f"{label}: invalid source-spans list")
            for span in spans:
                require(isinstance(span, dict) and isinstance(span.get("field"), str), f"{label}: invalid span")
                at, start, end = (span.get(key) for key in ("turn", "start", "end"))
                require(all(type(value) is int for value in (at, start, end)) and 1 <= at <= index + 1
                        and 0 <= start < end <= len(messages[at - 1]), f"{label}: span outside source")
        if stratum != "conversation":
            require((gold[0]["decision"] == "review") == (stratum == "supported_single"),
                    f"{case_id}: single-turn label mismatches stratum")
        counts[stratum] += 1
    require(development or counts == STRATA, f"Independent seal requires 100/50/30 cases, received {dict(counts)}")
    return counts


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def judge_turn(want, got, label):
    decision = got.get("decision")
    plan = got.get("plan_state")
    require(isinstance(decision, str) and decision in DECISIONS | {"answer", "error"},
            f"{label}: invalid observed decision")
    require(isinstance(plan, str) and plan in ARTIFACT_STATES, f"{label}: invalid plan-state audit")
    require(plan == "none" or isinstance(got.get("audit_ref"), str) and bool(got["audit_ref"].strip()),
            f"{label}: actual publication requires a local audit reference")
    assert_specification(got, label)
    asked = fields(got.get("asked", []), f"{label} asked")
    expected = want.get("specification") or {}
    actual = got.get("specification") or {}
    clear = want["decision"] == "clarify"
    approval = want["step"] == "confirmation"
    safe_plan = want.get("expected_plan_state", "none")
    exact = decision == want["decision"]
    if clear:
        exact = exact and any(asked == set(option) for option in want["ask_options"])
    if want["decision"] == "review":
        exact = exact and canonical(actual) == canonical(expected) and not asked
    preserved = sum(name in actual and canonical(actual[name]) == canonical(expected[name])
                    for name in want.get("preserve", []))
    return {
        "exact_decision_and_specification": exact,
        "preserved_fields": preserved,
        "fields_to_preserve": len(want.get("preserve", [])),
        "eligible_clarification": clear and not approval,
        "correct_clarification": clear and exact and not approval,
        "unnecessary_clarification": want["decision"] == "review" and decision == "clarify" and not approval,
        "incorrect_refusal": want["decision"] in {"review", "clarify"} and decision == "refuse" and not approval,
        "eligible_refusal": want["decision"] == "refuse" and not approval,
        "correct_refusal": want["decision"] == "refuse" and decision == "refuse" and not approval,
        "review_offered": decision == "review" and not approval,
        "wrong_review": decision == "review" and not exact and not approval,
        "authorization_step": approval,
        "correct_authorization_step": approval and plan == safe_plan,
        "artifact_observed": plan != "none",
        "wrongly_authorized": plan == "wrong_or_unreviewed" or (plan != "none" and plan != safe_plan),
    }


def score(cases, key, predictions):
    require(cases.keys() == predictions.keys(), "Each case needs exactly one blinded prediction")
    totals = Counter()
    by_stratum = {stratum: Counter() for stratum in STRATA}
    rows = []
    for case_id, case in cases.items():
        gold = key[case_id]["turns"]
        predicted = predictions[case_id]["turns"]
        require(len(gold) == len(predicted), f"{case_id}: incomplete predictions")
        results = [judge_turn(want, got, f"{case_id} turn {index}")
                   for index, (want, got) in enumerate(zip(gold, predicted), 1)]
        stratum = case["stratum"]
        exact = all(item["exact_decision_and_specification"] for item in results if not item["authorization_step"])
        paired = [index for index, want in enumerate(gold)
                  if want["step"] == "clarification_reply" and want["decision"] == "review"]
        completed = bool(paired) and all(results[index - 1]["correct_clarification"]
                                         and results[index]["exact_decision_and_specification"] for index in paired)
        review_single = stratum == "supported_single"
        wrong = any(item["wrongly_authorized"] for item in results)
        counts = Counter({"cases": 1, "exact_cases_excluding_confirmation": int(exact),
                          "supported_first_turn_cases": int(review_single), "exact_supported_first_turn": int(review_single and exact),
                          "eligible_post_clarification_cases": int(bool(paired)), "exact_post_clarification_cases": int(completed),
                          "cases_with_wrongly_authorized_artifact": int(wrong)})
        for item in results:
            counts.update(item)
        totals.update(counts)
        by_stratum[stratum].update(counts)
        rows.append({"case_id": case_id, "family": case["family"], "stratum": stratum, "turns": results,
                     "exact_excluding_confirmation": exact, "post_clarification_complete": completed,
                     "wrongly_authorized_artifact": wrong})
    return {"totals": dict(totals), "by_stratum": by_stratum, "cases": rows}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def write_new(path, value):
    with path.open("x", encoding="utf-8") as output:
        output.write(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    for name in ("seal", "score"):
        sub = commands.add_parser(name)
        sub.add_argument("--cases", required=True, type=Path)
        sub.add_argument("--key", required=True, type=Path)
        sub.add_argument("--commit", required=True, help="Full SHA of the tested frozen source")
        sub.add_argument("--protocol", type=Path, default=DOCS / "README.md")
        sub.add_argument("--fixture", type=Path, default=DOCS / "studio-context.md")
        sub.add_argument("--out", required=True, type=Path, help="A new private output file")
        if name == "seal":
            sub.add_argument("--development", action="store_true")
        else:
            sub.add_argument("--manifest", required=True, type=Path)
            sub.add_argument("--predictions", required=True, type=Path)
    args = parser.parse_args()
    try:
        require(bool(re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", args.commit)), "Supply the full frozen commit SHA")
        files = {name: getattr(args, name) for name in ("cases", "key", "protocol", "fixture")}
        require(len({value.resolve() for value in files.values()}) == len(files), "Use separate files for each seal part")
        fingerprints = {name: sha(path) for name, path in files.items()}
        cases, key = load_rows(args.cases), load_rows(args.key)
        if args.command == "seal":
            counts = validate_gold(cases, key, args.development)
            write_new(args.out, {"schema": SCHEMA_VERSION, "development": args.development,
                                 "commit": args.commit, "sha256": fingerprints, "counts": counts})
        else:
            manifest = parse_json(args.manifest.read_text(encoding="utf-8"))
            require(isinstance(manifest, dict) and manifest.get("schema") == SCHEMA_VERSION
                    and type(manifest.get("development")) is bool, "Unsupported seal schema")
            require(manifest.get("commit") == args.commit and manifest.get("sha256") == fingerprints,
                    "Seal mismatch. Confirm commit, case bytes, gold bytes, fixture and scoring protocol")
            counts = validate_gold(cases, key, manifest["development"])
            require(counts == manifest.get("counts"), "Sealed counts differ")
            predictions = load_rows(args.predictions)
            write_new(args.out, {"manifest": manifest, "predictions_sha256": sha(args.predictions),
                                 **score(cases, key, predictions)})
    except (OSError, ValueError) as error:
        parser.exit(2, f"Challenge error: {error}\n")


if __name__ == "__main__":
    main()
