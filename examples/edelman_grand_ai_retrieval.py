"""Exploratory retrieval ablation on the same frozen synthetic corpus."""
from argparse import ArgumentParser
from pathlib import Path
import re

import numpy as np
from sklearn.feature_extraction.text import CountVectorizer

from examples.edelman_grand_ai import CURRENCY, WAGE, corpus, counts, labeled, predict, train, write_json

# Curated rule cards are separate from user text. Every candidate refers to a card
# and a synthetic training example, and can only contribute to a draft intent.
CARD = {
    "wage_max": "Inclusive cap on wages in USD cents. Requires a currency amount and explicit ceiling. Review only.",
    "wage_lt": "An exclusive cap rejects equality. This operation is unsupported and cannot default to an inclusive cap.",
    "wage_min": "A minimum allowed wage outlay. A lower bound cannot substitute for a cost ceiling.",
    "wage_aim": "A soft wage target. Never compile it as a hard constraint.",
    "hours_max": "A maximum paid-hours rule for a named worker. Experimental label only.",
    "hours_aim": "A soft target for a worker's paid hours. Experimental label only.",
    "floor": "A minimum simultaneous worker count at an applicable scope. Experimental label only.",
    "headcount_cap": "An upper worker count bound at an applicable scope. Experimental label only.",
    "off": "Remove availability. Requires an approved worker, site, date and valid local interval. Review only.",
    "on": "Add availability. Requires an approved worker, site, date and valid local interval. Review only.",
    "preserve": "An existing commitment stays in force. Unsupported in this research review flow.",
    "wait": "A service wait-time guarantee. Coverage and queue objectives are distinct. Unsupported.",
    "other": "Unrecognized or unavailable capability. Do not fabricate or execute requirements.",
}


def compatible(text):
    if CURRENCY.search(text) or WAGE.search(text):
        return {"wage_max", "wage_lt", "wage_min", "wage_aim", "other"}
    if re.search(r"\b\d{2}:\d{2}\b", text):
        return {"off", "on", "other"}
    if re.search(r"\b\d+\s+(?:paid\s+)?hours?\b", text, re.I):
        return {"hours_max", "hours_aim", "other"}
    return set(CARD)


class BM25:
    def __init__(self, documents):
        self.vectorizer = CountVectorizer()
        terms = self.vectorizer.fit_transform(documents).astype(float).tocoo()
        document_length = np.ravel(terms.sum(axis=1))
        normalizer = 1.2 * (0.25 + 0.75 * document_length / document_length.mean())
        document_frequency = terms.getnnz(axis=0)
        idf = np.log1p((len(documents) - document_frequency + 0.5) / (document_frequency + 0.5))
        terms.data = idf[terms.col] * 2.2 * terms.data / (terms.data + normalizer[terms.row])
        self.documents = terms.tocsr()

    def rank(self, texts):
        query = self.vectorizer.transform(texts)
        query.data.fill(1)
        return (query @ self.documents.T).toarray()


def analyze(rows, training, index, model, weights):
    groups = [row["text"].split(" ; ") for row in rows]
    texts = [clause for group in groups for clause in group]
    label_names = list(model.classes_)
    examples = [labeled(row["requirements"][0]) for row in training]
    label_indices = {label: [i for i, found in enumerate(examples) if found == label] for label in CARD}
    raw = index.rank(texts)
    filtered = raw.copy()
    for row_number, text in enumerate(texts):
        forbidden = set(CARD) - compatible(text)
        for label in forbidden:
            filtered[row_number, label_indices[label]] = 0
    per_label = np.array([filtered[:, label_indices[label]].max(axis=1) for label in label_names]).T
    normalizer = per_label.sum(axis=1, keepdims=True)
    normalized = np.divide(per_label, normalizer, out=np.zeros_like(per_label), where=normalizer != 0)
    posteriors = model.predict_proba(texts)
    scores = {f"mixed_{weight}": (1 - weight) * posteriors + weight * normalized for weight in weights}
    flat = {}
    for name, array in scores.items():
        flat[name] = [(str(label_names[j]), float(array[i, j]), None) for i, j in enumerate(array.argmax(axis=1))]
    for name, matrix in (("bm25", raw), ("bm25_shape", filtered)):
        flat[name] = [
            (examples[j], float(matrix[i, j]), training[j]["requirements"][0])
            if matrix[i, j] > 0 else ("other", 0.0, None)
            for i, j in enumerate(matrix.argmax(axis=1))
        ]
    groups_by_arm = {}
    for name, path in flat.items():
        cursor = 0
        combinations = []
        for group in groups:
            combinations.append((group, path[cursor:cursor + len(group)]))
            cursor += len(group)
        groups_by_arm[name] = combinations
    # Independently retrieved clauses can contribute different rule cards in
    # a compound request. No neighbor slot value is copied into the proposal.
    evidence = []
    for row_number, clause in enumerate(texts):
        nearest = int(filtered[row_number].argmax())
        similarity = float(filtered[row_number, nearest])
        if similarity == 0:
            evidence.append({"clause": clause, "rule_card": None})
        else:
            evidence.append({"clause": clause, "rule_card": examples[nearest],
                             "family": training[nearest]["family"], "example": training[nearest]["text"],
                             "score": similarity})
    return groups_by_arm, evidence


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    splits = corpus()
    training, development, held = (splits[key] for key in ("train", "development", "held"))
    index = BM25([row["text"] for row in training])
    model = train(training, "combined")
    weights = (0, 0.25, 0.5, 0.75, 1)
    dev, _ = analyze(development, training, index, model, weights)
    development_scores = {arm: counts(development, predict(development, paths, policy="semantic_guard"))[0]
                          for arm, paths in dev.items()}
    mixture = max(
        (f"mixed_{weight}" for weight in weights),
        key=lambda arm: (development_scores[arm]["intents"], development_scores[arm]["exact_case"]),
    )
    held_sets, evidence = analyze(held, training, index, model, weights)
    report = {
        "note": "Exploratory addendum. The held corpus had already been read during error analysis. "
                "Weights chosen on development examples only. All held weights preserved.",
        "selected_mixture": mixture,
        "development_scores": development_scores,
        "held": {arm: counts(held, predict(held, paths, policy="semantic_guard"))[0]
                 for arm, paths in held_sets.items()},
    }
    write_json(out / "retrieval-ablation.json", report)
    write_json(out / "retrieval-evidence.json", {"rule_cards": CARD, "retrieved": evidence})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    run(args.out)
