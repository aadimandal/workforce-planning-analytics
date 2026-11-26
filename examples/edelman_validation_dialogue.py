"""Check the bounded team profile through the HTTP API against a synthetic database."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from examples.benchmark_adaptive_dialogue import checked
from examples.domain_orchestration_baseline import seed
from examples.reviewed_example_baseline import _counts


CASES = (
    "Would North probably be busy on Feb 7?",
    "How crowded are bookings likely to be at North this Saturday?",
    "Give me a forward look at the desk on February 7 at North.",
    "Does the predicted demand on 2026-02-07 for the desk role at South look quiet or busy?",
    "For North, is workload light or heavy this Saturday?",
    "Draft nothing. Tell me if North might be quiet next Saturday.",
    "What booking volume should we expect at North on 2026-02-07 for desk?",
    "Anything concerning for next Saturday at South?",
    "Would South be hectic?",
    "Could we review staffing next Saturday and then set aside funds?",
    "Give me a look ahead at North's booking volume on 2026-02-09 for the desk role.",
    "For South, estimate demand from 2026-02-06 to 2026-02-05 and guarantee wait under five minutes.",
    "Never forecast demand for North on 2026-02-08, even for desk.",
    "Download the proposed staffing plan for Saturday at North.",
    "Make Saturday cheaper and tell me where staff would be short.",
)


def counts(store, workspace):
    with store.transaction(write=False) as conn:
        totals = _counts(store, workspace)
        totals["jobs"] = conn.execute("SELECT count(*) FROM workspace_items WHERE workspace_id=? AND kind='job'",
                                      (workspace,)).fetchone()[0]
        totals["release_reviews"] = conn.execute("SELECT count(*) FROM workforce_change_reviews WHERE workspace_id=? AND kind='release'",
                                                 (workspace,)).fetchone()[0]
        totals["release_approvals"] = conn.execute("SELECT count(*) FROM workforce_change_approvals a JOIN workforce_change_reviews r "
                                                   "ON r.id=a.review_id WHERE r.workspace_id=? AND r.kind='release'",
                                                   (workspace,)).fetchone()[0]
    return totals


def review(client, context, store):
    source = context["base"]
    workspace = source["workspace_id"]
    before = counts(store, workspace)
    rows = []
    providers = checked(client.get("/api/chat/providers"))
    assert providers == {"default_mode": "rules", "ollama": {"status": "disabled", "models": []},
                         "gemini": {"status": "disabled"}}
    for index, message in enumerate(CASES):
        provider = {"mode": ("rules", "ollama", "gemini")[index % 3]}
        result = checked(client.post("/api/chat", json={**source, "message": message, "provider": provider}))
        assert result["run_id"] is None and result["engine"] == "rules" and result["ai"] is None, result
        assert not result.get("action") and set(result["understood"]) <= {"demand_forecast"}, result
        if message.startswith(("Never forecast", "Make Saturday cheaper")):
            assert not result.get("guided_start"), result
        rows.append({"message": message, "provider_requested": provider["mode"],
                     "reply": result["reply"], "tools": result["understood"],
                     "guided": (result.get("guided_start") or {}).get("kind")})
    assert counts(store, workspace) == before

    path = f"/api/workspaces/{workspace}/guided-decisions"
    forecast = checked(client.post("/api/chat", json={**source,
                       "message": "Please forecast demand there on 2026-02-10 for role trainer."}))
    correction = checked(client.post("/api/chat", json={**source, "conversation_id": forecast["conversation_id"],
                         "message": "The site I mean is South."}))
    assert client.post(path, json=forecast["guided_start"]).status_code == 409
    selected = checked(client.post(path, json=correction["guided_start"]))
    expected = {"location": "south", "role": "trainer", "start_date": "2026-02-10", "end_date": "2026-02-10"}
    assert selected["fields"] == expected, selected
    draft_path = path + "/" + selected["id"]
    assert client.post(draft_path + "/review", json={"revision": selected["revision"]}).status_code == 422
    selected = checked(client.patch(draft_path, json={"revision": selected["revision"], "changes": {}, "separate_scope": True}))
    run = checked(client.post(draft_path + "/review", json={"revision": selected["revision"]}))["handoff"]
    assert run["type"] == "forecast" and run["verification"]["ready"]
    assert {field: run["specification"]["canonical"][field] for field in expected} == expected

    recognized = checked(client.post("/api/chat", json={"workspace_id": workspace,
        "workforce_schedule_id": context["named"], "message": "Lee cannot work 2026-02-05."}))
    waiting = checked(client.post(path, json=recognized["guided_start"]))
    assert not recognized.get("action") and waiting["fields"]["absences"][0]["worker_id"] is None
    assert any(name.endswith("worker_id") for name in waiting["pending"]), waiting
    assert counts(store, workspace) == before
    budget = checked(client.post("/api/chat", json={**source, "message":
        "At North, cap payroll at 84.99 USD on 2026-02-05 and require full coverage."}))
    change = checked(client.post("/api/chat", json={**source, "conversation_id": budget["conversation_id"],
        "message": "Actually make that $85.00."}))
    assert {key:change["action"][key] for key in ("budget_cents", "location", "start_date", "coverage_policy")} == {
        "budget_cents":8500, "location":"north", "start_date":"2026-02-05", "coverage_policy":"require_full_coverage"}
    assert counts(store, workspace) == before
    return {"free_text_attempts": len(rows), "unexpected_operations": 0, "provider_catalog": providers,
            "unsupported_and_unfamiliar": rows, "retained_forecast_scope": expected,
            "ambiguous_employee_requires_choice": True, "explicit_budget_correction_preserved_scope": True,
            "operational_database_delta": {key: 0 for key in before}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="edelman-validation-dialogue-") as directory:
        os.environ.update(WORKFORCE_AI_DB=str(Path(directory) / "synthetic.sqlite"), WPA_DECISION_STUDIO_ONLY="1",
                          WPA_CHAT_PROVIDER="disabled", WPA_GEMINI_ENABLED="0", WPA_GEMINI_FREE_TIER_VERIFIED="0")
        from backend.main import app, store

        with TestClient(app) as client:
            receipt = review(client, seed(client), store)
    content = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(content, encoding="utf-8")
    print(content, end="")


if __name__ == "__main__":
    main()
