"""Bounded local CSV and XLSX ingestion for the browser and Streamlit workflows."""
from __future__ import annotations

import csv
import posixpath
import re
from io import BytesIO, StringIO
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from xml.parsers import expat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string, range_boundaries
from openpyxl.utils.exceptions import InvalidFileException

MAX_BYTES = 25 * 1024 * 1024
MAX_EXPANDED_BYTES = 64 * 1024 * 1024
MAX_ROWS = 100_001  # Header plus at most 100,000 records.
MAX_COLUMNS = 256
MAX_CELLS = 1_000_000
MAX_SHEETS = 24
MAX_CSV_FIELD_CHARS = 1_048_576
MAX_XLSX_TEXT_CHARS = 32_767
CONTENT_TYPES = {
    '.csv': {'text/csv', 'application/csv', 'text/plain', 'application/vnd.ms-excel', 'application/octet-stream'},
    '.xlsx': {'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'application/octet-stream'},
}
XLSX_PART = re.compile(r'(?:\[Content_Types\]\.xml|_rels/\.rels|docProps/(?:app|core|custom)\.xml|'
                       r'xl/(?:workbook|styles|sharedStrings|metadata|calcChain)\.xml|xl/_rels/workbook\.xml\.rels|'
                       r'xl/theme/theme\d+\.xml|xl/worksheets/[^/]+\.xml|'
                       r'xl/worksheets/_rels/[^/]+\.xml\.rels|xl/tables/table\d+\.xml)')
# Long CSV notes must survive the shared reader. The file byte limit also
# bounds the total text, and the column preflight bounds each row's width.
csv.field_size_limit(MAX_CSV_FIELD_CHARS)


def _safe_name(name: str) -> None:
    if not isinstance(name, str) or len(name) > 200 or re.search(r'[\\/:\x00-\x1f\x7f]', name):
        raise ValueError("Choose a plain filename without a directory or control characters.")
    if PurePosixPath(name).suffix.lower() not in {'.csv', '.xlsx'}:
        raise ValueError("Upload a CSV or .xlsx file.")


def validate_content_type(name: str, content_type: str | None) -> None:
    _safe_name(name)
    if content_type is not None and content_type.split(';', 1)[0].strip().lower() not in CONTENT_TYPES[PurePosixPath(name).suffix.lower()]:
        raise ValueError("The file content type must match a supported CSV or XLSX upload.")


def _dimensions(rows: int, cols: int) -> None:
    if rows > MAX_ROWS or cols > MAX_COLUMNS or rows * cols > MAX_CELLS:
        raise ValueError("Table exceeds the limit of 100,000 records, 256 columns or one million cells.")


def _frame(headers, rows, dtype):
    if not headers or any(value is None or not str(value).strip() for value in headers):
        raise ValueError("Every column needs a nonempty header.")
    columns = [str(value) for value in headers]
    if any(len(value) > 255 for value in columns) or len(set(columns)) != len(columns):
        raise ValueError("Column headers must be unique and at most 255 characters long.")
    frame = pd.DataFrame(rows, columns=columns)
    if dtype is not None:
        types = {key: val for key, val in dtype.items() if key in frame} if isinstance(dtype, dict) else dtype
        # Preserve absent cells; converting None to the text 'None' invents a value.
        frame = frame.astype(types).where(frame.notna(), None)
    return frame


def _check_csv_shape(raw):
    # csv.reader materializes a whole record. Bound its width before it can
    # allocate millions of empty fields in a single record. A quote opens a
    # quoted field only at its start, matching the reader's default dialect.
    quoted, fields, records = False, 1, 0
    field_start, escaped_quote = 0, -1
    for token in re.finditer(r'[",\r\n]', raw):
        mark = token[0]
        if mark == '"':
            if token.start() == escaped_quote:
                continue
            if quoted:
                if raw[token.end():token.end()+1] == '"':
                    escaped_quote = token.end()
                else:
                    quoted = False
            elif token.start() == field_start:
                quoted = True
        elif not quoted:
            field_start = token.end()
            if mark == ',':
                fields += 1
                if fields > MAX_COLUMNS:
                    raise ValueError('CSV exceeds the 256-column limit.')
            else:
                fields = 1
                if mark == '\n' or token.end() == len(raw) or raw[token.end()] != '\n':
                    records += 1
                    if records > MAX_ROWS:
                        raise ValueError('CSV exceeds the record limit.')


def _csv_table(content, dtype):
    try:
        if content.startswith((b'PK', b'MZ', b'\x7fELF', b'SQLite format 3\x00', b'\xd0\xcf\x11\xe0', b'%PDF')):
            raise ValueError("The file signature does not match a CSV text export.")
        raw = content.decode('utf-8-sig')
        if raw.lstrip().startswith('#!') or re.match(r'\s*(?:DROP|CREATE|ALTER)\s+(?:TABLE|DATABASE)\b', raw, re.I):
            raise ValueError("Scripts are unsupported. Choose a CSV business-data export.")
        if re.search(r'[\x00-\x08\x0b-\x0c\x0e-\x1f]', raw):
            raise ValueError("CSV contains unsupported control characters. Use a UTF-8 text export.")
        _check_csv_shape(raw)
        reader = csv.reader(StringIO(raw, newline=''), strict=True)
        headers = next(reader, [])
        _dimensions(1, len(headers))
        rows = []
        for row in reader:
            if not row:
                continue  # Empty physical lines are not records.
            if len(row) != len(headers):
                raise ValueError(f"CSV record on line {reader.line_num} has a different number of fields than the header.")
            _dimensions(len(rows) + 2, len(headers))
            rows.append([value if value != '' else None for value in row])
        return _frame(headers, rows, dtype)
    except csv.Error as exc:
        if str(exc).startswith('field larger than field limit'):
            raise ValueError(f"A CSV field exceeds {MAX_CSV_FIELD_CHARS:,} characters.") from exc
        raise ValueError("Invalid CSV. Use UTF-8, comma-separated fields and consistent quoting.") from exc
    except UnicodeError as exc:
        raise ValueError("Invalid CSV. Use UTF-8, comma-separated fields and consistent quoting.") from exc


def _inspect_xml(source, budget, package_name, members):
    """Reject active content and bound actual coordinates before openpyxl expands rows."""
    parser = expat.ParserCreate(namespace_separator='}')
    occupied_rows = occupied_cols = depth = 0
    text_lengths = []

    def reject_declaration(*args):
        raise ValueError("XLSX XML declarations referring to entities or DTDs are unsupported.")

    def start(name, attrs):
        nonlocal occupied_cols, occupied_rows, depth
        tag = name.rsplit('}', 1)[-1]
        depth += 1
        budget['elements'] += 1
        if depth > 64 or budget['elements'] > 4_000_000:
            raise ValueError("XLSX XML exceeds the structural limit.")
        if tag in {'f', 'formula', 'formula1', 'formula2', 'externalLink', 'oleObject', 'legacyDrawing'}:
            raise ValueError("Use a values-only XLSX export. Formula cells and active or linked content are unsupported.")
        if attrs.get('TargetMode', '').lower() == 'external' or 'macroenabled' in attrs.get('ContentType', '').lower():
            raise ValueError("External links and macro-enabled workbooks are unsupported.")
        if tag == 'Relationship':
            target = unquote(attrs.get('Target', ''))
            base = posixpath.dirname(posixpath.dirname(package_name))
            resolved = posixpath.normpath(posixpath.join(base, target)) if not target.startswith('/') else target[1:]
            if (not target or re.search(r'^[A-Za-z][A-Za-z0-9+.-]*:|^//|\\|[\x00-\x1f]', target)
                    or resolved not in members):
                raise ValueError("Unsupported workbook relationship target.")
        if re.search(r'vba|activex|oleobject|attachedtemplate|externallink|connections|querytable',
                     attrs.get('Type', '') + attrs.get('ContentType', ''), re.I):
            raise ValueError("Active or linked workbook content is unsupported.")
        if tag in {'si', 'is', 'v'}:
            text_lengths.append(0)
        if tag == 'dimension' and 'ref' in attrs:
            try:
                _, _, col, row = range_boundaries(attrs['ref'])
                _dimensions(row, col)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid or excessive worksheet dimensions.") from exc
        if tag == 'row':
            row = int(attrs.get('r', occupied_rows + 1))
            if row <= occupied_rows:
                raise ValueError("Worksheet rows must have increasing positive positions.")
            occupied_rows = row
            _dimensions(row, max(occupied_cols, 1))
        if tag == 'c':
            budget['actual_cells'] += 1
            if budget['actual_cells'] > MAX_CELLS:
                raise ValueError("Workbook exceeds one million physical cells across all sheets.")
            ref = re.fullmatch(r'([A-Z]{1,3})([1-9]\d{0,6})', attrs.get('r', ''))
            if not ref or int(ref[2]) != occupied_rows:
                raise ValueError("Invalid spreadsheet cell address.")
            occupied_cols = max(occupied_cols, column_index_from_string(ref[1]))
            _dimensions(occupied_rows, occupied_cols)
        if tag == 'sheet':
            budget['sheets'] += 1
            if budget['sheets'] > MAX_SHEETS:
                raise ValueError("The workbook exceeds the limit of 24 worksheets.")

    def end(_name):
        nonlocal depth
        depth -= 1
        if _name.rsplit('}', 1)[-1] in {'si', 'is', 'v'}:
            text_lengths.pop()

    def text(value):
        if text_lengths:
            text_lengths[-1] += len(value)
            if text_lengths[-1] > MAX_XLSX_TEXT_CHARS:
                raise ValueError("A workbook cell exceeds the 32,767-character text limit.")

    parser.StartDoctypeDeclHandler = reject_declaration
    parser.EntityDeclHandler = reject_declaration
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    parser.ParseFile(source)
    budget['cells'] += occupied_rows * occupied_cols
    if budget['cells'] > MAX_CELLS:
        raise ValueError("Workbook exceeds one million cells across all sheets.")


def _check_archive(content):
    with ZipFile(BytesIO(content)) as archive:
        members = archive.infolist()
        names = {entry.filename for entry in members}
        if len(members) > 512 or len(names) != len(members) or sum(e.file_size for e in members) > MAX_EXPANDED_BYTES:
            raise ValueError("The workbook exceeds the expanded-size or archive member limit, or contains duplicate members.")
        if not {'[Content_Types].xml', 'xl/workbook.xml'} <= names:
            raise ValueError("Invalid Excel workbook. Choose a values-only XLSX export.")
        budget = {'cells': 0, 'actual_cells': 0, 'sheets': 0, 'elements': 0}
        for member in members:
            name = member.filename
            if (re.search(r'[\\:\x00-\x1f]', name) or name.startswith('/') or '..' in name.split('/')
                    or member.flag_bits & 1 or member.compress_type not in {ZIP_DEFLATED, ZIP_STORED}):
                raise ValueError("Unsupported workbook archive member.")
            if member.is_dir():
                continue
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Workbook symbolic links are unsupported.")
            if XLSX_PART.fullmatch(name):
                with archive.open(member) as source:
                    _inspect_xml(source, budget, name, names)
            else:
                raise ValueError("Use a values-only workbook without embedded files or macros.")


def read_upload(name: str, content: bytes, dtype: object | None = None, sheet: str | None = None, *, content_type: str | None = None):
    """Return an untransformed table, worksheet names and selected worksheet name."""
    validate_content_type(name, content_type)
    if len(content) > MAX_BYTES:
        raise ValueError("File exceeds the 25 MB limit.")
    if name.lower().endswith('.csv'):
        if sheet is not None:
            raise ValueError("CSV files have no worksheets.")
        return _csv_table(content, dtype), [], None
    try:
        _check_archive(content)
        book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        try:
            names = [ws.title for ws in book.worksheets]
            if not names or (sheet is not None and sheet not in names):
                raise ValueError("Select an existing worksheet.")
            selected = book[sheet if sheet is not None else names[0]]
            selected.reset_dimensions()  # Some writer metadata underreports actual cells.
            iterator = selected.values
            headers = next(iterator, ())
            rows = []
            for row in iterator:
                if len(row) > len(headers):
                    raise ValueError("Worksheet contains data beyond the header columns.")
                rows.append(list(row) + [None] * (len(headers) - len(row)))
            return _frame(headers, rows, dtype), names, selected.title
        finally:
            book.close()
    except (BadZipFile, InvalidFileException, expat.ExpatError, KeyError, IndexError, OverflowError, TypeError, OSError, AttributeError, SyntaxError) as exc:
        raise ValueError("Invalid Excel workbook. Export the source again as values-only XLSX or CSV.") from exc


def read_uploaded_table(name: str, content: bytes, dtype: object | None = None, *, sheet: str | None = None) -> pd.DataFrame:
    return read_upload(name, content, dtype, sheet)[0]


def read_upload_isolated(name: str, content: bytes, dtype: object | None = None, sheet: str | None = None,
                         *, content_type: str | None = None):
    """Parse in a short-lived process, returning only bounded normalized scalar data."""
    from isolated_tabular import parse_isolated

    validate_content_type(name, content_type)
    if len(content) > MAX_BYTES:
        raise ValueError("File exceeds the 25 MB limit.")
    headers, rows, sheets, selected = parse_isolated(name, content, sheet=sheet, content_type=content_type)
    return _frame(headers, rows, dtype), sheets, selected
