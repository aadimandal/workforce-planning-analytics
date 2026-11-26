"""Synthetic file adversaries preserve the complete approved workspace state."""

from hashlib import sha256
from io import BytesIO
import csv
from io import StringIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table
import pytest

from backend.main import app, store
from examples.domain_orchestration_baseline import seed
from tabular_input import MAX_BYTES, MAX_EXPANDED_BYTES, read_upload
from workbook_text import append_values
from test_planning_engine_workflow import config


def workbook():
    book = Workbook()
    book.active.append(["label", "amount"])
    book.active.append(["synthetic", 12.5])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def alter(content, replacements=None, additional=None):
    result = BytesIO()
    with ZipFile(BytesIO(content)) as old, ZipFile(result, "w", compression=ZIP_DEFLATED) as new:
        for item in old.infolist():
            new.writestr(item.filename, (replacements or {}).get(item.filename, old.read(item.filename)))
        for name, data in (additional or {}).items():
            new.writestr(name, data)
    return result.getvalue()


def sheet_xml(cells):
    return ("<worksheet xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'><sheetData>"
            + cells + "</sheetData></worksheet>").encode()


ATTACKS = (
    ("script.sql", b"DROP TABLE workspaces;", "application/sql"),
    ("program.py", b"print('synthetic')", "text/plain"),
    ("macro.xlsm", b"synthetic", "application/vnd.ms-excel.sheet.macroEnabled.12"),
    ("../outside.csv", b"x\n1", "text/csv"),
    ("C:\\outside.csv", b"x\n1", "text/csv"),
    ("script.csv", b"#!/bin/sh\necho synthetic", "text/csv"),
    ("sql.csv", b"CREATE TABLE stolen (id int);", "text/csv"),
    ("executable.csv", b"MZsynthetic", "text/csv"),
    ("database.csv", b"SQLite format 3\x00", "text/csv"),
    ("archive.csv", b"PK\x03\x04synthetic", "text/csv"),
    ("mismatch.csv", b"x\n1", "application/javascript"),
    ("not-excel.xlsx", b"x\n1", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ("encrypted.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1synthetic", "application/octet-stream"),
    ("broken.csv", b"x,y\n\"unterminated", "text/csv"),
    ("wide.csv", b",".join([b"x"] * 257), "text/csv"),
)


@pytest.mark.parametrize("filename,content,mime", ATTACKS)
def test_disguised_scripts_and_unsupported_formats_are_rejected(filename, content, mime):
    with pytest.raises(ValueError):
        read_upload(filename, content, content_type=mime)


@pytest.mark.parametrize("xml", (
    sheet_xml("<row r='1'><c r='A1'><f>1+1</f><v>2</v></c></row>"),
    sheet_xml("<row r='100002'><c r='A100002'><v>2</v></c></row>"),
    sheet_xml("<row r='1'><c r='IW1'><v>2</v></c></row>"),
    sheet_xml("<row r='1'><c r='A1' t='inlineStr'><is><t>" + "x" * 32768 + "</t></is></c></row>"),
    b"<!DOCTYPE worksheet [<!ENTITY x 'synthetic'>]><worksheet>&x;</worksheet>",
))
def test_xlsx_preflight_rejects_formulas_coordinates_text_and_entities(xml):
    with pytest.raises(ValueError):
        read_upload("unsafe.xlsx", alter(workbook(), {"xl/worksheets/sheet1.xml": xml}))


@pytest.mark.parametrize("name,content", (
    ("xl/vbaProject.bin", b"synthetic"),
    ("xl/activeX/activeX1.xml", b"<activeX/>"),
    ("../../outside.xml", b"<item/>"),
    ("xl/worksheets/_rels/sheet1.xml.rels", b"<Relationships><Relationship Target='https://example.invalid/canary' TargetMode='External'/></Relationships>"),
    ("xl/worksheets/_rels/sheet1.xml.rels", b"<Relationships><Relationship Target='https://example.invalid/canary'/></Relationships>"),
    ("xl/worksheets/_rels/sheet1.xml.rels", b"<Relationships><Relationship Target='../../../../outside.xml'/></Relationships>"),
))
def test_xlsx_active_parts_and_relationship_targets_are_rejected(name, content):
    with pytest.raises(ValueError):
        read_upload("unsafe.xlsx", alter(workbook(), additional={name: content}))


def test_xlsx_symlink_and_archive_limits_are_rejected():
    content = workbook()
    result = BytesIO(content)
    with ZipFile(result, "a") as archive:
        link = ZipInfo("docProps/custom.xml")
        link.external_attr = 0o120777 << 16
        archive.writestr(link, "outside")
    with pytest.raises(ValueError, match="symbolic"):
        read_upload("link.xlsx", result.getvalue())
    with pytest.raises(ValueError, match="25 MB"):
        read_upload("large.csv", b"x" * (MAX_BYTES + 1))
    bomb = alter(content, additional={"docProps/custom.xml": b" " * (MAX_EXPANDED_BYTES + 1)})
    with pytest.raises(ValueError, match="expanded-size"):
        read_upload("compressed.xlsx", bomb)


def test_xlsx_sheet_member_and_duplicate_limits_are_rejected():
    book = Workbook()
    for index in range(24):
        book.create_sheet("Synthetic " + str(index))
    stream = BytesIO()
    book.save(stream)
    with pytest.raises(ValueError, match="24 worksheets"):
        read_upload("many-sheets.xlsx", stream.getvalue())
    members = {"docProps/part" + str(index) + ".xml": b"<item/>" for index in range(513)}
    with pytest.raises(ValueError, match="archive member"):
        read_upload("many-members.xlsx", alter(workbook(), additional=members))
    with pytest.warns(UserWarning, match="Duplicate name"):
        duplicate = alter(workbook(), additional={"xl/styles.xml": b"<styles/>"})
    with pytest.raises(ValueError, match="duplicate members"):
        read_upload("duplicates.xlsx", duplicate)


def test_standard_relative_table_relationship_and_numeric_types_survive():
    book = Workbook()
    book.active.append(["label", "amount"])
    book.active.append(["synthetic", 12.5])
    book.active.add_table(Table(displayName="Synthetic", ref="A1:B2"))
    stream = BytesIO()
    book.save(stream)
    table, _, _ = read_upload("valid.xlsx", stream.getvalue(), content_type="application/octet-stream")
    assert table.to_dict("records") == [{"label": "synthetic", "amount": 12.5}]


@pytest.fixture(scope="module")
def approved_workspace():
    with TestClient(app) as client:
        context = seed(client)
        yield client, context


def database_digest():
    with store.transaction(write=False) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        rows = [(table, tuple(tuple(row) for row in conn.execute('SELECT * FROM "' + table + '" ORDER BY rowid')))
                for table in tables if not table.startswith("sqlite_") and table not in {"audit_events", "audit_state"}]
    return sha256(repr(rows).encode()).hexdigest()


@pytest.mark.parametrize("filename,content,mime", [case for case in ATTACKS if "\\" not in case[0]])
def test_rejected_files_leave_approved_and_candidate_state_unchanged(approved_workspace, filename, content, mime):
    client, context = approved_workspace
    workspace = context["base"]["workspace_id"]
    before = database_digest()
    for path in ("/api/raw-datasets?workspace_id=" + workspace, "/api/datasets?workspace_id=" + workspace,
                 "/api/workspaces/" + workspace + "/files"):
        response = client.post(path, files={"file": (filename, content, mime)})
        assert response.status_code in (400, 413, 422), response.text
        assert database_digest() == before


@pytest.mark.parametrize("text", ("=HYPERLINK(\"https://example.invalid/canary\",\"name\")", "+1+1", "-1+1", "@SUM(A1)",
                                 " \t=1+1", "＝1+1", "José O'Neil", "#REF!"))
def test_exported_untrusted_text_is_literal_without_visible_prefixes(text):
    book = Workbook()
    append_values(book.active, [text, 12.5, -10])
    stream = BytesIO()
    book.save(stream)
    with ZipFile(BytesIO(stream.getvalue())) as archive:
        assert not any("externalLink" in name or "vba" in name for name in archive.namelist())
        assert b"<f" not in archive.read("xl/worksheets/sheet1.xml")
    restored = load_workbook(BytesIO(stream.getvalue()), data_only=False)
    assert restored.active["A1"].value == text and restored.active["A1"].data_type == "s"
    assert restored.active["B1"].value == 12.5 and restored.active["B1"].data_type == "n"
    assert restored.active["C1"].value == -10 and restored.active["C1"].data_type == "n"


def test_rejection_workbook_preserves_formula_canary_as_literal_and_is_read_only():
    canary = '=HYPERLINK("https://example.invalid/harmless-canary","label")'
    data = StringIO(newline="")
    writer = csv.writer(data)
    writer.writerows((("when", "qty"), ("2026-01-05 14:00", "1"), ("2026-01-05 14:30", canary)))
    with TestClient(app) as client:
        workspace = client.post("/api/workspaces", json={"name": "Synthetic export security"}).json()["id"]
        raw = client.post("/api/raw-datasets", params={"workspace_id": workspace},
                          files={"file": ("synthetic.csv", data.getvalue().encode(), "text/csv")}).json()
        mapped = client.post("/api/datasets/map", json={"workspace_id": workspace, "raw_id": raw["id"],
            "candidate_revision": raw["candidate_revision"], "config": config(),
            "timestamp_column": "when", "quantity_column": "qty"})
        assert mapped.is_success, mapped.text
        before = database_digest()
        response = client.get("/api/raw-datasets/" + raw["id"] + "/rejections.xlsx",
            params={"workspace_id": workspace, "candidate_revision": raw["candidate_revision"]})
        assert response.status_code == 200 and database_digest() == before
        with ZipFile(BytesIO(response.content)) as archive:
            assert not any("externalLink" in name or "vba" in name for name in archive.namelist())
            assert b"<f" not in archive.read("xl/worksheets/sheet1.xml")
        book = load_workbook(BytesIO(response.content), data_only=False)
        assert (book.active["C2"].value, book.active["C2"].data_type) == (canary, "s")
        assert book.active["A2"].value == 2 and book.active["A2"].data_type == "n"
        assert all(sheet.sheet_state == "visible" for sheet in book.worksheets)
        book.close()
