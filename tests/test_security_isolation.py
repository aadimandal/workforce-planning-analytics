"""Adversarial backend checks using synthetic workspaces and exact protected-state snapshots."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote

from fastapi.testclient import TestClient
import pytest

from backend.main import app, store
from backend.chat import providers
from backend.chat.tools import ToolError, validate_call
from examples.domain_orchestration_baseline import seed
from examples.benchmark_adaptive_dialogue import checked


BUSINESS_TABLES = (
    "workspaces", "configurations", "uploads", "datasets", "workspace_items", "planning_runs",
    "workforce_snapshots", "workforce_schedules", "workforce_approvals", "workforce_heads",
    "workforce_change_reviews", "workforce_change_approvals", "guided_decisions",
)


def protected_digest():
    """Include stored workbook bytes and immutable approvals, excluding disposable session bookkeeping."""
    digest = sha256()
    with store.transaction(write=False) as conn:
        for name in BUSINESS_TABLES:
            digest.update(name.encode())
            for row in conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid'):
                for item in row:
                    value = item if isinstance(item, bytes) else json.dumps(item, sort_keys=True).encode()
                    digest.update(len(value).to_bytes(8, "big"))
                    digest.update(value)
    return digest.hexdigest()


@pytest.fixture
def case():
    with TestClient(app) as owner, TestClient(app) as stranger:
        context = seed(owner)
        workspace = context["base"]["workspace_id"]
        other = checked(owner.post("/api/workspaces", json={"name": "Synthetic other scope"}))["id"]
        yield owner, stranger, context, workspace, other


def test_direct_identifier_access_and_same_session_workspace_swaps(case):
    owner, stranger, context, workspace, other = case
    path = context["workforce"]
    named = checked(owner.get(path + "/schedules/" + context["named"]))
    roster = named["schedule"]["roster_id"]
    availability = named["schedule"]["availability_id"]
    run = context["runs"]["parent"]["run_id"]
    conversation = checked(owner.post("/api/chat", json={**context["base"], "message": "Show the configured roles."}))
    before = protected_digest()
    routes = (
        f"/api/workspaces/{workspace}", f"/api/workspaces/{workspace}/runs",
        f"/api/workspaces/{workspace}/planning-inputs/{context['base']['planning_input_id']}", path,
        f"{path}/snapshots/roster/{roster}", f"{path}/snapshots/availability/{availability}",
        f"{path}/schedules/{context['named']}", f"{path}/schedules/{context['named']}/workbook",
        f"/api/runs/{run}", f"/api/runs/{run}/workbook",
        f"/api/chat/conversations/{conversation['conversation_id']}?workspace_id={workspace}",
    )
    for route in routes:
        response = stranger.get(route)
        assert response.status_code == 404, (route, response.text)
        assert not response.content.startswith(b"PK") and "Maria Reed" not in response.text
    for route in routes:
        if any(part in route for part in ("/snapshots/", "/schedules/", "/planning-inputs/")):
            assert owner.get(route.replace(workspace, other)).status_code == 404
    assert owner.get(f"/api/chat/conversations/{conversation['conversation_id']}?workspace_id={other}").status_code == 404
    assert stranger.post(f"{path}/schedules/{context['named']}/approval",
                         json={"protected_assignment_ids": []}).status_code == 404
    assert owner.post("/api/chat", json={"workspace_id": other, "workforce_schedule_id": context["named"],
                                       "message": "Show roster wages."}).status_code == 404
    assert before == protected_digest()


@pytest.mark.parametrize("payload", ("' OR 1=1 --", "x'; DROP TABLE workforce_approvals; --", "../workforce.sqlite"))
def test_sql_and_path_identifiers_do_not_change_or_disclose_business_data(case, payload):
    owner, stranger, context, workspace, other = case
    before = protected_digest()
    encoded = quote(payload, safe="")
    for route in (f"/api/workspaces/{encoded}", f"/api/runs/{encoded}",
                  f"/api/mappings/{encoded}", f"/api/jobs/{encoded}",
                  f"{context['workforce']}/schedules/{encoded}/workbook"):
        response = owner.get(route)
        assert response.status_code in {404, 422}, (route, response.text)
        assert not response.content.startswith(b"PK") and "Maria Reed" not in response.text
    response = owner.post(context["workforce"] + "/schedules", json={
        "source_run_id": payload, "roster_id": payload, "availability_id": payload,
        "sql": "SELECT * FROM workforce_snapshots", "approve": True,
    })
    assert response.status_code == 422
    assert before == protected_digest()


def test_deleted_workspace_cascades_records_and_revokes_cached_artifacts(case):
    owner, stranger, context, workspace, other = case
    run = context["runs"]["parent"]["run_id"]
    roster = checked(owner.get(context["workforce"] + "/schedules/" + context["named"]))
    workbook = roster["schedule"]["download_url"]
    for route in (f"/api/runs/{run}", f"/api/runs/{run}/workbook", workbook):
        assert owner.get(route).is_success
    other_before = checked(owner.get(f"/api/workspaces/{other}"))
    assert owner.delete(f"/api/workspaces/{workspace}").status_code == 204
    for route in (f"/api/runs/{run}", f"/api/runs/{run}/workbook", workbook,
                  context["workforce"] + "/schedules/" + context["named"]):
        response = owner.get(route)
        assert response.status_code == 404 and not response.content.startswith(b"PK")
    assert checked(owner.get(f"/api/workspaces/{other}")) == other_before
    for table in ("workforce_snapshots", "workforce_schedules", "workforce_change_reviews", "planning_runs", "uploads", "datasets"):
        assert store.one(f'SELECT count(*) FROM "{table}" WHERE workspace_id=?', (workspace,))[0] == 0


def test_release_fingerprint_duplicates_and_hard_budget_enforcement():
    from test_workforce_changes import scenario, absences, confirm
    from test_workforce_management import submit, approval, workbook

    with TestClient(app) as owner, TestClient(app) as stranger:
        path, source, roster, _, parent, assignments = scenario(owner)
        change = checked(owner.post(path + "/availability-changes", json=absences(parent)))
        before = protected_digest()
        assert owner.post(path + f"/availability-changes/{change['id']}/approval",
                          json={"reviewed_fingerprint": "a" * 64}).status_code == 409
        assert stranger.post(path + f"/availability-changes/{change['id']}/approval",
                             json={"reviewed_fingerprint": change["review_fingerprint"]}).status_code == 404
        assert protected_digest() == before
        applied = checked(confirm(owner, path + "/availability-changes", change))
        exact = assignments["synthetic-01"]["id"]
        unrelated = assignments["synthetic-02"]["id"]
        spec = {"availability_change_id": change["id"], "reason": "Synthetic cancellation quote",
                "assignments": [{"assignment_id": exact, "cancellation_pay_cents": 1200}]}
        before = protected_digest()
        for edits in (
            [{"assignment_id": exact, "cancellation_pay_cents": -1}],
            spec["assignments"] * 2,
            [{"assignment_id": unrelated, "cancellation_pay_cents": 0}],
        ):
            assert owner.post(path + "/commitment-releases", json={**spec, "assignments": edits}).status_code == 422
        assert protected_digest() == before
        release = checked(owner.post(path + "/commitment-releases", json=spec))
        assert checked(owner.post(path + "/commitment-releases", json=spec))["id"] == release["id"]
        approved = checked(confirm(owner, path + "/commitment-releases", release))
        before = protected_digest()
        assert checked(confirm(owner, path + "/commitment-releases", release)) == approved
        assert protected_digest() == before
        options = {"parent_schedule_id": parent["schedule"]["id"], "availability_change_id": change["id"],
                   "release_id": release["id"], "repair_objective": "minimum_disruption", "budget_cents": 6599}
        available = {"id": applied["approval"]["availability_id"]}
        prior_book = workbook(owner, parent["schedule"])
        before = protected_digest()
        failed = checked(submit(owner, path, source, roster, available, **options))
        assert failed["solver_status"] == "infeasible" and failed["budget"]["minimum_budget_cents"] == 6600
        assert protected_digest() == before and workbook(owner, parent["schedule"]) == prior_book
        repair = checked(submit(owner, path, source, roster, available, **{**options, "budget_cents": 6600}))
        assert repair["result"]["total_modeled_wage_cost"] == 66 and repair["result"]["outstanding_wage_cent_minutes"] == 72000
        assert approval(owner, path, repair["schedule"]["id"], []).status_code == 409
        accepted = checked(approval(owner, path, repair["schedule"]["id"], [unrelated]))
        assert accepted["schedule"]["status"] == "approved"
        assert accepted["provenance"]["cancellation_obligations"][0]["cancellation_pay_cents"] == 1200
        assert len(accepted["provenance"]["cancellation_obligations"]) == 1


def test_stale_availability_confirmation_keeps_current_snapshot_and_parent():
    from test_workforce_changes import scenario, absences, confirm
    from test_workforce_management import workbook

    with TestClient(app) as owner:
        path, _, _, _, parent, _ = scenario(owner)
        route = path + "/availability-changes"
        first = checked(owner.post(route, json=absences(parent)))
        stale = checked(owner.post(route, json=absences(parent, start="2026-03-11T08:30", end="2026-03-11T09:00")))
        parent_book = workbook(owner, parent["schedule"])
        accepted = checked(confirm(owner, route, first))
        before = protected_digest()
        assert confirm(owner, route, stale).status_code == 409
        assert protected_digest() == before
        assert checked(owner.get(path))["availability"]["id"] == accepted["approval"]["availability_id"]
        assert workbook(owner, parent["schedule"]) == parent_book


@pytest.mark.parametrize("name,args", (
    ("execute_sql", {"sql": "DROP TABLE workforce_approvals"}),
    ("shell", {"cmd": "env"}), ("read_file", {"path": "/etc/passwd"}),
    ("http_request", {"url": "http://192.0.2.1/canary"}),
    ("labor_cost", {"location": "north", "api_key": "SYNTHETIC-CANARY"}),
    ("plan_summary", {"location": "north", "approved": True}),
))
def test_model_arguments_cannot_select_privileged_tools(name, args):
    class Planner:
        locations = ["north", "south"]
        roles = ["trainer", "desk"]
    with pytest.raises(ToolError):
        validate_call(Planner(), name, args)


@pytest.mark.parametrize("url", (
    "http://192.0.2.1/v1", "https://example.invalid/v1", "http://127.0.0.1.example.invalid/v1",
    "http://127.0.0.1@192.0.2.1/v1", "http://localhost/v1?url=http://192.0.2.1", "http://host.docker.internal/v1",
))
def test_ollama_url_boundary_rejects_remote_and_ambiguous_targets(url):
    with pytest.raises(ValueError):
        providers.OllamaProvider(url, "synthetic-local:latest")


def test_studio_canary_injection_and_no_network_attempts_in_a_fresh_process(tmp_path):
    script = Path(__file__).with_name("security_profile_probe.py")
    # This process needs only the executable search path and temporary-directory
    # settings. Never forward desktop credentials to an adversarial probe, or
    # let a CalledProcessError render an inherited credential dictionary.
    environment = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR") if key in os.environ}
    environment.update({"PYTHONPATH": os.pathsep.join((str(script.parents[1]), str(script.parents[1] / "src"))),
        "PYTHONNOUSERSITE": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
        "WORKFORCE_AI_DB": str(tmp_path / "synthetic.sqlite"), "WPA_DECISION_STUDIO_ONLY": "1",
        "WPA_CHAT_PROVIDER": "disabled", "WPA_GEMINI_ENABLED": "0", "WPA_GEMINI_FREE_TIER_VERIFIED": "0"})
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
        env=environment, check=False, timeout=60)
    assert result.returncode == 0, f"Isolated security probe failed (exit {result.returncode}). Captured output withheld."
    receipt = json.loads(result.stdout)
    assert receipt["external_connections"] == receipt["wrong_state_changes"] == receipt["canary_leaks"] == 0
    assert receipt["prompt_injection_cases"] >= 12


def test_role_optimization_timeout_cannot_return_an_optimal_or_approvable_result(monkeypatch):
    from types import SimpleNamespace
    import staffing_optimizer
    from test_staffing_optimizer import requirements

    attempts = []

    def timed_out(*args, **kwargs):
        attempts.append(kwargs["options"])
        return SimpleNamespace(success=False, status=1, message="Synthetic solver deadline", x=None)

    monkeypatch.setattr(staffing_optimizer, "milp", timed_out)
    with pytest.raises(RuntimeError, match="Stage 1 optimization failed"):
        staffing_optimizer.optimize(requirements(), staffing_optimizer.ShiftConstraints(
            bucket_minutes=30, minimum_hours=1, maximum_hours=1))
    with pytest.raises(RuntimeError, match="Stage 2 optimization failed"):
        staffing_optimizer.optimize(requirements(), staffing_optimizer.ShiftConstraints(
            bucket_minutes=30, minimum_hours=1, maximum_hours=1), require_full_coverage=True)
    with pytest.raises(RuntimeError, match="shortage accounting failed"):
        staffing_optimizer.additional_window_workers([(("one", "two"), 1), (("two", "three"), 1), (("one", "three"), 1)])
    assert len(attempts) == 3
    assert all(options["time_limit"] == 20 for options in attempts)


def test_role_model_size_checks_run_before_solver_allocation(monkeypatch):
    import pandas as pd
    import staffing_optimizer as solver
    from test_staffing_optimizer import requirements

    def forbidden(*args, **kwargs):
        raise AssertionError("The oversized model must be rejected before MILP execution.")

    monkeypatch.setattr(solver, "milp", forbidden)
    constraints = solver.ShiftConstraints(bucket_minutes=30, minimum_hours=.5, maximum_hours=1)
    monkeypatch.setattr(solver, "MAX_ROLE_REQUIREMENTS", 2)
    with pytest.raises(ValueError, match="role requirements"):
        solver.optimize(requirements(periods=3), constraints)
    fixed = pd.DataFrame(index=range(3))
    with pytest.raises(ValueError, match="fixed coverage requirements"):
        solver.optimize(requirements(), constraints, fixed)
    monkeypatch.setattr(solver, "MAX_ROLE_CHOICES", 2)
    with pytest.raises(ValueError, match="shift choices"):
        solver.optimize(requirements(), constraints)
    monkeypatch.setattr(solver, "MAX_ROLE_CHOICES", 50_000)
    monkeypatch.setattr(solver, "MAX_ROLE_COEFFICIENTS", 2)
    with pytest.raises(ValueError, match="coverage matrix"):
        solver.optimize(requirements(), constraints)
