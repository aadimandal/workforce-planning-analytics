import pytest
from fastapi import HTTPException

from backend.study_mode import study_manifest


def test_study_gate_is_explicit_and_loopback_only():
    for host, settings in (("127.0.0.1", {}), ("192.0.2.10", {"WPA_STUDY_MODE": "rehearsal"})):
        with pytest.raises(HTTPException) as failure:
            study_manifest(host, settings)
        assert failure.value.status_code == 404


def test_approved_study_requires_a_frozen_commit_and_identifies_actual_source():
    with pytest.raises(HTTPException) as failure:
        study_manifest("::1", {"WPA_STUDY_MODE": "approved", "WPA_STUDY_RELEASE_SHA": "short"})
    assert failure.value.status_code == 409
    manifest = study_manifest("::1", {"WPA_STUDY_MODE": "approved", "WPA_STUDY_RELEASE_SHA": "ab" * 20})
    assert manifest["release_commit"] == "ab" * 20
    assert len(manifest["source_fingerprint"]) == 64
    assert manifest["mode"] == "approved"
    rehearsal = study_manifest("127.0.0.1", {"WPA_STUDY_MODE": "rehearsal"})
    assert rehearsal["release_commit"] is None and rehearsal["mode"] == "rehearsal"
