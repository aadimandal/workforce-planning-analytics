from examples.domain_orchestration_explain import ExplanationCase, ExplanationSelection, select


FACTS = {"price": "The verified price is $355.00.", "scope": "This is a synthetic full-coverage result.",
         "other": "The documented minimum for a different plan is $315.00."}


def test_exact_retrieval_bypasses_model():
    case = ExplanationCase("exact", "What is the price?", FACTS, ("price",), True)

    def cannot_call(*_):
        raise AssertionError("An exact verified lookup never requires a model.")

    result = select(case, cannot_call)
    assert result["mode"] == "deterministic"
    assert result["answer"] == FACTS["price"]


def test_model_orders_exact_verified_facts():
    case = ExplanationCase("explain", "Explain the price and its scope.", FACTS, ("price", "scope"))
    requests = []

    def reorder(prompt, schema):
        requests.append((prompt, schema))
        return {"evidence_ids": ["scope", "price"]}

    result = select(case, reorder)
    assert len(requests) == 1 and requests[0][1] == ExplanationSelection.model_json_schema()
    assert result["mode"] == "verified_model_order"
    assert result["answer"] == " ".join((FACTS["scope"], FACTS["price"]))


def test_wrong_financial_claim_or_changed_assumption_is_never_rendered():
    case = ExplanationCase("explain", "Explain the price and its scope.", FACTS, ("price", "scope"))
    normal = select(case)
    for candidate in [
        {"evidence_ids": ["price", "scope"], "prose": "Guaranteed payroll savings of $999.00."},
        {"evidence_ids": ["price", "production_savings"]},
        {"evidence_ids": ["price", "other"]},
        {"evidence_ids": ["price", "price", "scope"]},
        {"evidence_ids": ["price"]},
    ]:
        result = select(case, lambda *_: candidate)
        assert result["mode"] == "deterministic_fallback"
        assert result["answer"] == normal["answer"]
        assert result["reason"]
