from examples.reviewed_example_cards import complementary_cards, fixed_card


def card_ids(operation, text, prior_terms=None):
    return [card["id"] for card in complementary_cards(operation, text, prior_terms)]


def test_card_selection_is_operation_local_and_bounded():
    assert fixed_card("unknown") == []
    assert complementary_cards("unknown", "forecast") == []
    for operation in ("wage", "absence", "forecast", "repair", "protected", "queue"):
        baseline, = fixed_card(operation)
        assert complementary_cards(operation, "please proceed") == [baseline]
        assert set(baseline) == {"id", "text", "terms", "unresolved", "tags"}

    text = "Keep the protected commitment, guarantee a 20-minute break, and start no earlier than 8:15."
    assert card_ids("repair", text) == ["teach-repair-keep-commitment", "teach-repair-break"]
    assert card_ids("wage", text) == ["teach-wage-break", "teach-wage-shift-bounds"]


def test_retrieval_chooses_new_requirement_coverage_and_uses_prior_terms():
    assert card_ids("queue", "Guarantee wait under twelve minutes.") == ["teach-queue-base"]
    assert card_ids("queue", "Guarantee wait and 90% service level.") == ["teach-queue-wait-and-service"]
    assert card_ids("repair", "Keep the 20-minute break.") == ["teach-repair-break"]
    assert card_ids("repair", "Keep the 20-minute break.", {"latest_end": "19:00"}) == [
        "teach-repair-break", "teach-repair-shift-bounds"
    ]
    assert card_ids("protected", "Release commitment G3 for $3.50.") == ["teach-protected-base"]
    assert card_ids("protected", "Do not release commitment G3.") == ["teach-protected-negation"]


def test_reference_and_coverage_signals_keep_distinct_meanings():
    assert card_ids("forecast", "Forecast that same week.") == ["teach-forecast-date-reference"]
    assert card_ids("wage", "Require full coverage and allow shortages.") == ["teach-wage-coverage-conflict"]
    assert card_ids("wage", "Require full coverage and do not allow shortages.") == ["teach-wage-base"]
    assert card_ids("wage", "Don't require full coverage. Allow shortages.") == ["teach-wage-base"]


def test_demonstrations_are_independent_copies():
    selected, = complementary_cards("absence", "That employee is away.")
    selected["unresolved"].clear()
    selected["terms"]["worker_id"] = "made-up"
    restored, = complementary_cards("absence", "That employee is away.")
    assert restored["unresolved"] == ["worker_id"]
    assert "worker_id" not in restored["terms"]
