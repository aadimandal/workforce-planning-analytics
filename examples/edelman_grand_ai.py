"""Offline workforce intent, retrieval, and review selectivity experiment."""
from argparse import ArgumentParser
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import resource
import statistics
import sys
from time import perf_counter

import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, make_pipeline

from examples.edelman_grand_ai_cases import (
    ALIASES, CALIBRATION, DAYS, DEVELOPMENT, HELD, LABELS, LOCATIONS, PEOPLE,
    TRAIN, WEEKDAYS, atom, case, spec,
)

SUPPORTED = {"wage_max", "on", "off"}
AMOUNT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?"
CURRENCY = re.compile(
    rf"(?:\$|USD\s+)\s*(?P<prefix>{AMOUNT})(?!\d|[.,]\d)"
    rf"|(?<![\d,.])(?P<suffix>{AMOUNT})\s*(?:USD|US dollars)\b",
    re.I,
)
WAGE = re.compile(r"payroll|\bwages?\b|\bstaff pay\b|\blabor(?: pay| bill| check)?\b|staff(?:ing)? costs", re.I)
CAP = re.compile(r"\b(?:at most|no more than|(?:do not|prohibited) exceed(?:ing)?|mustn.t go over|up to|or less|don.t cross|upper limit|hard budget|max(?:imum)?|anything (?:higher|above)|cannot rise past|cannot happen|stops at|top(?:s| of| out)?|bigger than|not a dollar beyond|range ends|ceiling|end point is included|endpoint is included|capped at)\b", re.I)
UPPER_CONTRARY = re.compile(r"strictly|at least|no less|not allow .*higher|meets or exceeds|minimum|already (?:too much|crossed)|\bunder\s*\$|\bbelow\b|\bnear\b|\baround\b|\bprefer\b|\broughly\b|\boptional\b|\babout\b|\bsuggested\b|\baim\b", re.I)
OFF = re.compile(r"\b(?:cannot|unavailable|not available|off duty|absent|blackout|block(?:ed)?|ring out|rang out|unable|remove|no work|exclude|take .* off)\b", re.I)
ON = re.compile(r"\b(?:available|can work|can pick up|free to work|add (?:availability|a window)|open .*availability|opt into|allow assignment|offered to take|freed up|can be assigned|can roster|open for work)\b", re.I)
APPROVAL_CUES = {
    "wage_max": CAP,
    "off": OFF,
    "on": ON,
}
AMBIGUITY = re.compile(r"\b(?:CAD|EUR|GBP|AUD|unlisted|unknown branch|haven.t picked)\b|[€£]", re.I)
NON_USD = re.compile(r"\b(?:CAD|EUR|GBP|AUD)\b|[€£]", re.I)
NEGATIVE_MONEY = re.compile(
    r"(?:-|\bnegative\s+)\s*(?:\$|USD\b|\d[\d,.]*\s*(?:USD|US dollars)\b)", re.I,
)
THRESHOLDS = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
TYPED_LABEL = {values: label for label, values in LABELS.items()}


def labeled(value):
    return TYPED_LABEL[tuple(value[field] for field in ("type", "relation", "unit", "strength"))]


def partition(name, families, count, offset):
    rows = []
    for label, templates in families.items():
        for family_index, template in enumerate(templates):
            seen = set()
            for index in range(count):
                value = offset + 1223 * index + 113 * family_index
                person = tuple(PEOPLE)[(index + family_index) % len(PEOPLE)]
                site = tuple(LOCATIONS)[(index // 3 + family_index) % len(LOCATIONS)]
                day_index = (2 * index + family_index) % len(DAYS)
                day = DAYS[day_index]
                date_text = day if index % 2 else WEEKDAYS[day_index]
                start = f"{7 + index % 8:02d}:00"
                end = f"{9 + index % 8:02d}:00"
                hours, workers, minutes = 21 + index % 18, 2 + index % 5, 4 + index % 7
                scope = (f" at {site} on {date_text}", f" on {date_text}", "")[index % 3]
                text = template.format(
                    usd=f"${value // 100:,}.{value % 100:02d}", scope=scope, person=person,
                    site=site, when=f" on {date_text}", start=start, end=end, hours=hours,
                    count=workers, minutes=minutes,
                )
                if text in seen:
                    continue
                seen.add(text)
                fields = {}
                if label.startswith("wage"):
                    fields["value"] = value
                    if scope:
                        fields["day"] = day
                    if scope.startswith(" at"):
                        fields["site"] = LOCATIONS[site]
                if label.startswith("hours"):
                    fields["value"] = hours
                if label in {"floor", "headcount_cap"}:
                    fields.update(value=workers, site=LOCATIONS[site], day=day)
                if label in {"off", "on"}:
                    fields.update(site=LOCATIONS[site], day=day, start=start, end=end)
                if label in {"off", "on", "hours_max", "hours_aim", "preserve"}:
                    fields["worker"] = PEOPLE[person]
                if label == "wait":
                    fields["value"] = minutes
                disposition = "review" if label in SUPPORTED else "unsupported"
                rows.append(case(f"{name}/{label}/{family_index}", disposition, atom(text, label, **fields)))
    return rows


def corpus():
    splits = {
        "train": partition("train", TRAIN, 26, 120100),
        "development": partition("development", DEVELOPMENT, 8, 260300),
        "calibration": partition("calibration", CALIBRATION, 8, 370500),
        "held": list(HELD),
    }
    splits["calibration"].extend((
        case("calibration/unclear_ledger", "clarify",
             atom("The max payroll is $690.37 pending a decision whether we pick $600.31 instead.", "wage_max")),
        case("calibration/unknown_worker", "clarify",
             atom("Gale Upton cannot work at South on Wednesday 08:00 to 10:00.", "off",
                  site="south", day=DAYS[2], start="08:00", end="10:00")),
        case("calibration/plural_change", "unsupported",
             atom("Set a hard payroll budget of $690.37.", "wage_max", value=69037),
             atom("Keep the approved shift assigned to Noah Reed.", "preserve", worker="e-noah")),
    ))
    claimed_families, claimed_texts = set(), set()
    for rows in splits.values():
        families = {row["family"] for row in rows}
        texts = {row["text"] for row in rows}
        if claimed_families.intersection(families) or claimed_texts.intersection(texts):
            raise ValueError("Overlapping family names or exact text across partitions")
        if len(texts) != len(rows):
            raise ValueError("Duplicate examples within a partition")
        claimed_families.update(families)
        claimed_texts.update(texts)
    return splits


def normalized(text, label):
    result = spec(label)
    sites = {value for term, value in (LOCATIONS | ALIASES).items()
             if re.search(rf"\b{re.escape(term)}\b", text, re.I)}
    people = {value for term, value in PEOPLE.items()
              if re.search(rf"\b(?:{re.escape(term)}|{re.escape(value)})\b", text, re.I)}
    dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text))
    dates.update(DAYS[index] for index, day in enumerate(WEEKDAYS)
                 if re.search(rf"\b{day}\b", text, re.I))
    if label in {"wage_max", "wage_lt", "wage_min", "wage_aim", "floor", "headcount_cap", "on", "off"}:
        if len(sites) == 1:
            result["site"] = next(iter(sites))
        if len(dates) == 1 and dates <= set(DAYS):
            result["day"] = next(iter(dates))
    if len(people) == 1 and label in {"on", "off", "hours_max", "hours_aim", "preserve"}:
        result["worker"] = next(iter(people))
    if label.startswith("wage"):
        values = {int(Decimal((hit["prefix"] or hit["suffix"]).replace(",", "")) * 100)
                  for hit in CURRENCY.finditer(text)}
        if len(values) == 1 and not NON_USD.search(text) and not NEGATIVE_MONEY.search(text):
            result["value"] = values.pop()
    if label in {"hours_max", "hours_aim", "floor", "headcount_cap", "wait"}:
        units = {"floor": "workers?|people|staff", "headcount_cap": "workers?|people|staff",
                 "wait": "minutes?", "hours_max": "(?:paid )?hours?", "hours_aim": "(?:paid )?hours?"}
        counts = set(re.findall(rf"\b(\d+)\s+(?:{units[label]})\b", text, re.I))
        if len(counts) == 1:
            result["value"] = int(counts.pop())
    if label in {"on", "off"}:
        clock = re.findall(r"\b(?:[01]\d|2[0-3]):[0-5]\d\b", text)
        if len(clock) == 2 and clock[0] < clock[1]:
            result.update(start=clock[0], end=clock[1])
    return result


def verify_amount_regressions():
    assert normalized("At North on 2026-03-19 cap wages at $850.75.", "wage_max")["value"] == 85075
    assert normalized("USD 796.08.", "wage_max")["value"] == 79608
    assert normalized("1,105.81 USD", "wage_max")["value"] == 110581
    for text in ("-$512.84", "negative 512.84 USD", "$512.841", "$51,28", "1,20 USD"):
        assert "value" not in normalized(text, "wage_max"), text


def rules(text):
    if WAGE.search(text):
        if re.search(r"no less|at least|floor|minimum|below .* forbidden|forbids .* below", text, re.I):
            return "wage_min"
        if re.search(r"strictly|less than|too high|too much|under\s*\$|already crossed|meets or exceeds", text, re.I):
            return "wage_lt"
        if re.search(r"\b(?:aim|prefer|near|around|roughly|desirable|optional|suggested|neighborhood|goal)\b", text, re.I):
            return "wage_aim"
        if CAP.search(text):
            return "wage_max"
    if re.search(r"\b(?:hours|time clock)\b", text, re.I):
        if re.search(r"prefer|aim|about|roughly|if practical|possible|goal", text, re.I):
            return "hours_aim"
        return "hours_max"
    if re.search(r"\b(?:staff|workers|people|workers?)\b", text, re.I) and re.search(r"\b\d+\b", text):
        return "floor" if re.search(r"at least|no fewer|floor|minimum|or more|below", text, re.I) else "headcount_cap"
    if re.search(r"\b(?:wait|queue|minutes)\b", text, re.I):
        return "wait"
    if re.search(r"approved|confirmed|published|protected|committed", text, re.I):
        return "preserve"
    if OFF.search(text):
        return "off"
    if ON.search(text):
        return "on"
    return "other"


def disposition(clauses, labels, values, confidence, threshold, policy):
    if any(label not in SUPPORTED for label in labels):
        return "unsupported"
    if len(labels) != 1:
        return "clarify"
    text, label, value = clauses[0], labels[0], values[0]
    required = {"value"} if label == "wage_max" else {"worker", "site", "day", "start", "end"}
    if not required <= value.keys() or min(confidence) < threshold:
        return "clarify"
    if policy == "semantic_guard":
        if AMBIGUITY.search(text) or not APPROVAL_CUES[label].search(text):
            return "clarify"
        if label == "wage_max" and (not WAGE.search(text) or UPPER_CONTRARY.search(text)):
            return "clarify"
        if label == "on" and OFF.search(text):
            return "clarify"
    return "review"


def features(variant):
    word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
    char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True, min_df=2)
    return {"word": word, "char": char, "combined": FeatureUnion([("word", word), ("char", char)])}[variant]


def train(rows, variant):
    model = make_pipeline(features(variant), LogisticRegression(max_iter=300, C=4, random_state=42))
    model.fit([row["text"] for row in rows], [labeled(row["requirements"][0]) for row in rows])
    return model


def scores_for(rows, arms, retrieval, training, whole=False):
    clauses = [[row["text"]] if whole else row["text"].split(" ; ") for row in rows]
    flat = [clause for group in clauses for clause in group]
    results = {"rules": [(rules(clause), 1.0, None) for clause in flat]}
    matrix = retrieval.transform(flat) @ retrieval.transform([row["text"] for row in training]).T
    matrix = matrix.toarray()
    nearest = matrix.argmax(axis=1)
    results["retrieval"] = [(labeled(training[index]["requirements"][0]), float(matrix[i, index]),
                             training[index]["requirements"][0]) for i, index in enumerate(nearest)]
    for name, model in arms.items():
        posterior = model.predict_proba(flat)
        argmax = posterior.argmax(axis=1)
        results[name] = [
            (str(model.classes_[index]), float(posterior[i, index]), None) for i, index in enumerate(argmax)
        ]
    for name, flat_result in results.items():
        grouped, start = [], 0
        for group in clauses:
            grouped.append((group, flat_result[start:start + len(group)]))
            start += len(group)
        results[name] = grouped
    return results


def predict(rows, paths, threshold=0.0, policy="permissive", copy=False, oracle=None):
    predictions = []
    for row, (clauses, path) in zip(rows, paths, strict=True):
        labels = [result[0] for result in path]
        confidence = [result[1] for result in path]
        if oracle == "intent":
            labels = [labeled(gold) for gold in row["requirements"]]
        values = [
            example if copy else normalized(clause, label)
            for clause, label, (_, _, example) in zip(clauses, labels, path, strict=True)
        ]
        if oracle == "slots":
            values = [
                spec(label, **{field: value for field, value in gold.items()
                               if field not in {"type", "relation", "unit", "strength"}})
                for label, gold in zip(labels, row["requirements"], strict=True)
            ]
        decision = disposition(clauses, labels, values, confidence, threshold, policy)
        predictions.append({"family": row["family"], "decision": decision, "requirements": values,
                            "confidence": confidence, "labels": labels})
    return predictions


def counts(rows, predictions):
    stats = Counter()
    confusion = Counter()
    for row, predicted in zip(rows, predictions, strict=True):
        expected = row["requirements"]
        actual = predicted["requirements"]
        right = actual == expected
        goal, decision = row["decision"], predicted["decision"]
        stats["cases"] += 1
        stats["coverage"] += decision == "review"
        stats["eligible"] += goal == "review"
        stats["correct_review"] += decision == goal == "review" and right
        stats["unsafe_review"] += decision == "review" and (goal != "review" or not right)
        stats["wrong_scope_or_intent"] += decision == goal == "review" and not right
        stats["incorrect_refusal"] += goal == "review" and decision == "unsupported"
        stats["unnecessary_clarification"] += goal == "review" and decision == "clarify"
        stats["exact_semantics"] += right
        stats["exact_case"] += right and goal == decision
        stats["right_decision"] += goal == decision
        stats["ambiguity_clarified"] += goal == decision == "clarify"
        stats["expected_clarification"] += goal == "clarify"
        stats["supported_refusal"] += goal == decision == "unsupported"
        stats["expected_refusal"] += goal == "unsupported"
        stats["atoms"] += len(expected)
        stats["expected_slots"] += sum(len(item) - 4 for item in expected)
        stats["emitted_slots"] += sum(len(item) - 4 for item in actual)
        for gold, candidate in zip(expected, actual):
            stats["intents"] += labeled(gold) == labeled(candidate)
            stats["correct_slots"] += sum(candidate.get(field) == value for field, value in gold.items()
                                          if field not in {"type", "relation", "unit", "strength"})
            confusion[f"{labeled(gold)} => {labeled(candidate)}"] += 1
    return dict(stats), dict(confusion)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run(out, only_freeze):
    verify_amount_regressions()
    out.mkdir(parents=True, exist_ok=True)
    splits = corpus()
    payload = json.dumps(splits, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(payload).hexdigest()
    freeze = out / "frozen-corpus.json"
    if freeze.exists() and hashlib.sha256(freeze.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Corpus differs from existing receipt {freeze}")
    if not freeze.exists():
        freeze.write_bytes(payload)
    manifest = {
        "sha256": digest,
        "partitions": {p: {"cases": len(rows), "families": len({row["family"] for row in rows})}
                       for p, rows in splits.items()},
        "origin": "Agent-authored, reproducible synthetic families and fixed authored holdout. No human annotation.",
    }
    write_json(out / "manifest.json", manifest)
    print(json.dumps(manifest, sort_keys=True), flush=True)
    if only_freeze:
        return

    training, development, calibration, held = (splits[name] for name in ("train", "development", "calibration", "held"))
    start = perf_counter()
    arms = {name: train(training, name) for name in ("word", "char", "combined")}
    retrieval = features("word").fit([row["text"] for row in training])
    training_ms = (perf_counter() - start) * 1000
    dev_scores = scores_for(development, arms, retrieval, training)
    dev = {name: counts(development, predict(development, paths))[0] for name, paths in dev_scores.items()}
    chosen = max(arms, key=lambda name: (dev[name]["intents"], dev[name]["exact_semantics"]))
    learning_curve = {}
    for families_per_label in (1, 3, 6):
        sample = [row for row in training if int(row["family"].split("/")[-1]) < families_per_label]
        sample_model = train(sample, chosen) if families_per_label != 6 else arms[chosen]
        paths = scores_for(development, {"curve": sample_model}, retrieval, training)["curve"]
        learning_curve[families_per_label] = {"examples": len(sample), **counts(development, predict(development, paths))[0]}
    cal_path = scores_for(calibration, {chosen: arms[chosen]}, retrieval, training)[chosen]
    cal_grid = {threshold: counts(calibration, predict(calibration, cal_path, threshold, "semantic_guard"))[0]
                for threshold in THRESHOLDS}
    viable = [threshold for threshold, stat in cal_grid.items() if stat["unsafe_review"] == 0]
    # If zero observed unsafe reviews is unattainable with the model, offer no reviews.
    selected = max(viable, key=lambda value: (cal_grid[value]["correct_review"], -value), default=1.01)
    held_path = scores_for(held, arms, retrieval, training)
    estimates = {name: predict(held, path) for name, path in held_path.items()}
    estimates["retrieval_copy"] = predict(held, held_path["retrieval"], copy=True)
    estimates["learned_guard"] = predict(held, held_path[chosen], policy="semantic_guard")
    estimates["learned_selected"] = predict(held, held_path[chosen], selected, "semantic_guard")
    estimates["rules_guard"] = predict(held, held_path["rules"], policy="semantic_guard")
    whole_path = scores_for(held, {chosen: arms[chosen]}, retrieval, training, whole=True)[chosen]
    estimates["learned_unsegmented"] = predict(held, whole_path)
    estimates["oracle_intent"] = predict(held, held_path[chosen], oracle="intent")
    estimates["oracle_slots"] = predict(held, held_path[chosen], oracle="slots")
    predictions = {name: {"metrics": counts(held, result)[0], "confusion": counts(held, result)[1],
                          "cases": result} for name, result in estimates.items()}
    held_grid = {threshold: counts(held, predict(held, held_path[chosen], threshold, "semantic_guard"))[0]
                 for threshold in THRESHOLDS}
    warm_clauses = [clause for row in held for clause in row["clauses"]]
    batch_samples = []
    for _ in range(15):
        tick = perf_counter()
        label_predictions = arms[chosen].predict_proba(warm_clauses)
        [normalized(clause, str(arms[chosen].classes_[row.argmax()]))
         for clause, row in zip(warm_clauses, label_predictions, strict=True)]
        batch_samples.append((perf_counter() - tick) * 1000)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    metrics = {
        "manifest": manifest,
        "runtime": {"python": sys.version.split()[0], "sklearn": sklearn.__version__,
                    "training_all_models_ms": training_ms, "inference_batch_median_ms": statistics.median(batch_samples),
                    "inference_clauses": len(warm_clauses),
                    "process_peak_rss_mib": rss / (1024**2 if sys.platform == "darwin" else 1024)},
        "development": dev, "chosen": chosen, "learning_curve": learning_curve,
        "calibration_grid": cal_grid, "selected_threshold": selected,
        "held_grid": held_grid, "held": {name: result["metrics"] for name, result in predictions.items()},
    }
    write_json(out / "predictions.json", predictions)
    write_json(out / "metrics.json", metrics)
    print(json.dumps({"chosen": chosen, "threshold": selected, "held": metrics["held"]}, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--freeze-only", action="store_true")
    args = parser.parse_args()
    run(args.out, args.freeze_only)
