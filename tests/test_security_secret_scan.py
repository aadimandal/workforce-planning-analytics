from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from examples.security_secret_scan import assert_release_content, scan_content


def test_nested_workbook_credential_scan_redacts_values():
    canary = "AIza" + "a" * 35
    workbook = BytesIO()
    with ZipFile(workbook, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", "<t>" + canary + "</t>")
    release = BytesIO()
    with ZipFile(release, "w") as archive:
        archive.writestr("export.xlsx", workbook.getvalue())
    findings, limits, count = scan_content(release.getvalue(), "candidate.zip")
    assert not limits and count == 3
    assert findings == [{"location": "candidate.zip!export.xlsx!xl/sharedStrings.xml",
                         "category": "google_api_key", "line": 1, "fixture_marker": False}]
    assert canary not in json.dumps(findings)
    with pytest.raises(ValueError) as error:
        assert_release_content("candidate.zip", release.getvalue())
    assert canary not in str(error.value)


def test_prepublication_blocks_marked_test_credential_and_keeps_plain_names():
    token = ("gh" + "p_") + "a" * 36
    findings, limits, _ = scan_content(("synthetic token " + token).encode(), "fixture.txt")
    assert findings[0]["fixture_marker"] and not limits
    with pytest.raises(ValueError):
        assert_release_content("fixture.txt", token.encode())
    assert_release_content("employees.csv", b"display_name,hourly_wage\nO'Connor,18.00\n")
