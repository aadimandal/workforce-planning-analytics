"""Fresh synthetic paraphrases testing operation and location authority."""
import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.mark.parametrize("message", [
    "Predict demand for an unlisted Cedar branch next week.",
    "What demand should we expect at the Pine Hill store next week?",
])
def test_unknown_location_does_not_broaden_to_all_sites(message):
    with TestClient(app) as client:
        response = client.post("/api/chat", json={"message": message, "provider": {"mode": "rules"}})
    assert response.is_success
    result = response.json()
    assert "Choose a location" in result["reply"]
    assert not result["run_id"] and not result["facts"] and not result["download_url"]


def test_simultaneous_headcount_is_distinct_from_shift_list():
    with TestClient(app) as client:
        response = client.post("/api/chat", json={"message": "How many workers should be on duty for the next week?",
                                                   "provider": {"mode": "rules"}})
    assert response.is_success
    assert response.json()["understood"] == ["staffing_plan"]
