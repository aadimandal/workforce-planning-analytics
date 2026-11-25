from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
import pytest

from examples.domain_orchestration_frameworks import InterpretationRejected, ReviewConflict, ReviewRecord, Workflow, interpret


class StrictProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    site: str
    cap: int


class BackendApproval:
    """Use the same protected manager endpoint as the existing application UI."""

    def __init__(self, routes, clients):
        self.routes = routes
        self.clients = clients

    def read(self, actor, review_ref):
        response = self.clients[actor].get(self.routes[review_ref] + "/" + review_ref)
        if response.status_code == 404:
            raise PermissionError("The actor has no workspace access.")
        assert response.is_success, response.text
        review = response.json()
        receipt = (review.get("approval") or {}).get("id")
        return ReviewRecord(review["review_fingerprint"], receipt)

    def apply_if_current(self, actor, review_ref, fingerprint):
        response = self.clients[actor].post(self.routes[review_ref] + "/" + review_ref + "/approval",
                                            json={"reviewed_fingerprint": fingerprint})
        if response.status_code == 409:
            raise ReviewConflict("The application rejected stale review evidence.")
        assert response.is_success, response.text
        return response.json()["approval"]["id"]


@pytest.fixture(autouse=True)
def no_internet(monkeypatch):
    def blocked(*_args, **_kwargs):
        raise AssertionError("Opening a socket from these local framework tests is forbidden.")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)


@pytest.mark.parametrize("arm", ["B", "C", "D"])
def test_identical_prompt_schema_validations_and_one_call(arm):
    if arm != "B":
        pytest.importorskip("pydantic_ai")
    if arm == "D":
        pytest.importorskip("langgraph")

    prompt = "Explicitly scoped synthetic wage cap."
    expected = StrictProposal.model_json_schema()
    for result in ({"site": "north", "cap": 2741},
                   {"site": "north", "cap": "2741"},
                   {"site": "north", "cap": 2741, "unreviewed_cost": 1},
                   {"site": "north"}):
        calls = []

        def transport(message, schema):
            calls.append((message, schema))
            return result

        if result == {"site": "north", "cap": 2741}:
            observed = interpret(arm, prompt, StrictProposal, transport)
            assert observed.model_dump() == result
        else:
            with pytest.raises(InterpretationRejected):
                interpret(arm, prompt, StrictProposal, transport)

        assert calls == [(prompt, expected)]


def stage(backend, endpoint, parent, **changes):
    from test_workforce_changes import absences

    response = backend.post(endpoint, json=absences(parent, **changes))
    assert response.is_success, response.text
    return response.json()


def test_sqlite_restart_requires_actor_and_current_authoritative_availability(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")

    from backend.main import app
    from backend.session_access import COOKIE
    from test_workforce_changes import scenario

    path = tmp_path / "checkpoints.sqlite"
    manager, stranger = "test-manager-marker-should-not-persist", "test-stranger"
    with TestClient(app) as user, TestClient(app) as outsider:
        base, _, _, _, parent, _ = scenario(user)
        route = base + "/availability-changes"
        original = stage(user, route, parent)
        rival = stage(user, route, parent, start="2026-03-11T00:01")
        cancelled = stage(user, route, parent, start="2026-03-11T00:02")
        originals = (original, rival, cancelled)
        routes = {review["id"]: route for review in originals}
        ids = [uuid4().hex for _ in originals]
        authority = BackendApproval(routes, {manager: user, stranger: outsider})

        with Workflow.local(path, authority) as workflow:
            for thread, review in zip(ids, originals):
                result = workflow.start(thread=thread, actor=manager, review_ref=review["id"])
                assert result.status == "pending_review" and result.receipt_ref is None
            assert workflow.decide(thread=ids[2], actor=manager, decision="cancel",
                                   fingerprint=cancelled["review_fingerprint"]).status == "cancelled"
            assert user.get(base).json()["availability"]["version"] == 1

        with Workflow.local(path, authority) as reopened:
            with pytest.raises(PermissionError):
                reopened.decide(thread=ids[0], actor=stranger, decision="approve",
                                fingerprint=original["review_fingerprint"])
            with pytest.raises(ReviewConflict, match="cancel"):
                reopened.decide(thread=ids[2], actor=manager, decision="approve",
                                fingerprint=cancelled["review_fingerprint"])

        # The second interpreter loads both persisted DBs fresh. Its opaque session
        # lives in the subprocess environment, never in checkpoint state or output.
        payload = {"route": route, "id": original["id"], "actor": manager, "thread": ids[0],
                   "fingerprint": original["review_fingerprint"], "checkpoint": str(path)}
        child = subprocess.run([sys.executable, "-c", """
import json, os, sys
from dataclasses import asdict
from pathlib import Path
from fastapi.testclient import TestClient
sys.path.insert(0, str(Path.cwd() / 'tests'))
from backend.main import app
from backend.session_access import COOKIE
from examples.domain_orchestration_frameworks import Workflow
from test_domain_orchestration_frameworks import BackendApproval
from socket import socket
def reject_socket(*args):
    raise AssertionError('This process must use only the local ASGI client.')
socket.connect = reject_socket
payload = json.loads(os.environ['DOMAIN_ORCH_TEST_PAYLOAD'])
with TestClient(app) as client:
    client.cookies.set(COOKIE, os.environ['DOMAIN_ORCH_TEST_SESSION'])
    authority = BackendApproval({payload['id']: payload['route']}, {payload['actor']: client})
    with Workflow.local(Path(payload['checkpoint']), authority) as workflow:
        result = workflow.decide(thread=payload['thread'], actor=payload['actor'],
                                 decision='approve', fingerprint=payload['fingerprint'])
print(json.dumps(asdict(result)))
"""], env={**os.environ, "DOMAIN_ORCH_TEST_PAYLOAD": json.dumps(payload),
           "DOMAIN_ORCH_TEST_SESSION": user.cookies.get(COOKIE), "WPA_CHAT_PROVIDER": "disabled", "WPA_GEMINI_ENABLED": "0"},
            cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True, text=True, timeout=30)
        applied = json.loads(child.stdout)
        assert applied["status"] == "applied"
        assert applied["receipt_ref"] == user.get(route + "/" + original["id"]).json()["approval"]["id"]

        with Workflow.local(path, authority) as lifecycle:
            repeat = lifecycle.decide(thread=ids[0], actor=manager, decision="approve",
                                      fingerprint=original["review_fingerprint"])
            assert repeat.receipt_ref == applied["receipt_ref"]
            with pytest.raises(ReviewConflict, match="stale"):
                lifecycle.decide(thread=ids[1], actor=manager, decision="approve",
                                 fingerprint=rival["review_fingerprint"])
        assert user.get(base).json()["availability"]["version"] == 2
        assert user.get(route + "/" + cancelled["id"]).json()["approval"] is None
        assert manager.encode() not in path.read_bytes()
        assert user.cookies.get(COOKIE).encode() not in path.read_bytes()


def test_competing_graph_approvals_keep_one_paid_obligation(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")

    from backend.main import app
    from test_workforce_changes import scenario

    with TestClient(app) as client:
        base, _, _, _, parent, assigned = scenario(client)
        availability = base + "/availability-changes"
        review = stage(client, availability, parent)
        response = client.post(availability + "/" + review["id"] + "/approval",
                               json={"reviewed_fingerprint": review["review_fingerprint"]})
        assert response.is_success
        route = base + "/commitment-releases"
        assignment = assigned["synthetic-01"]
        release = client.post(route, json={"availability_change_id": review["id"], "reason": "Synthetic test",
                                           "assignments": [{"assignment_id": assignment["id"],
                                                            "cancellation_pay_cents": 1125}]})
        assert release.is_success, release.text
        item = release.json()
        authority = BackendApproval({item["id"]: route}, {"manager": client})
        participants = [uuid4().hex for _ in range(2)]
        path = tmp_path / "approvals.sqlite"

        with Workflow.local(path, authority) as workflow:
            for thread in participants:
                assert workflow.start(thread=thread, actor="manager", review_ref=item["id"]).status == "pending_review"

        def approve(thread):
            with Workflow.local(path, authority) as workflow:
                return workflow.decide(thread=thread, actor="manager", decision="approve",
                                       fingerprint=item["review_fingerprint"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(approve, participants)
        assert first.status == second.status == "applied"
        record = client.get(route + "/" + item["id"]).json()
        assert first.receipt_ref == second.receipt_ref == record["approval"]["id"]
        assert record["outstanding_wage_cent_minutes"] == 1125 * 60
        assert len(client.get(base).json()["schedules"]) == 1


def test_replay_after_effect_before_checkpoint_reads_application_receipt(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")

    from backend.main import app
    from test_workforce_changes import scenario

    class InterruptedApproval(BackendApproval):
        calls = 0

        def apply_if_current(self, actor, review_ref, fingerprint):
            self.calls += 1
            super().apply_if_current(actor, review_ref, fingerprint)
            raise RuntimeError("The actuator returned no result after committing.")

    with TestClient(app) as client:
        base, _, _, _, parent, _ = scenario(client)
        route = base + "/availability-changes"
        review = stage(client, route, parent)
        path = tmp_path / "replay.sqlite"
        thread = uuid4().hex
        authority = InterruptedApproval({review["id"]: route}, {"manager": client})
        action = {"thread": thread, "actor": "manager", "decision": "approve", "fingerprint": review["review_fingerprint"]}

        with Workflow.local(path, authority) as workflow:
            assert workflow.start(thread=thread, actor="manager", review_ref=review["id"]).status == "pending_review"
            with pytest.raises(RuntimeError, match="after committing"):
                workflow.decide(**action)

        record = client.get(route + "/" + review["id"]).json()
        with Workflow.local(path, authority) as reopened:
            with pytest.raises(ReviewConflict, match="already recorded"):
                reopened.decide(**{**action, "decision": "cancel"})
            assert reopened.decide(**action).receipt_ref == record["approval"]["id"]
            assert reopened.decide(**action).receipt_ref == record["approval"]["id"]
        assert authority.calls == 1
        assert client.get(base).json()["availability"]["version"] == 2
