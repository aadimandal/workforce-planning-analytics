"""Local, descriptive inspection of an original attachment. No data goes to a provider."""
from __future__ import annotations

from hashlib import sha256
import json
import re
from uuid import uuid4

import numpy as np
import pandas as pd
from fastapi import File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from starlette.formparsers import MultiPartException
from pydantic import BaseModel, Field

from backend.session_access import actor
from tabular_input import MAX_BYTES, read_upload_isolated as read_upload, validate_content_type


KINDS = {
    'timestamp': {'timestamp', 'bucket_start', 'order_timestamp', 'transaction_timestamp', 'transaction_date', 'booking_date', 'order_date', 'datetime', 'date'},
    'time': {'time', 'order_time', 'transaction_time', 'booking_time'},
    'location': {'location', 'store', 'store_id', 'location_id', 'store_location', 'site_id', 'warehouse_id'},
    'quantity': {'quantity', 'transaction_qty', 'units_sold', 'qty', 'demand_units', 'order_quantity'},
    'employee': {'employee', 'employee_id', 'staff_id', 'worker_id', 'employee_name'},
    'wage': {'wage', 'hourly_wage', 'hourly_rate', 'hourly_cost', 'salary'},
    'cost': {'cost', 'unit_cost', 'labor_cost', 'total_cost'},
    'transaction': {'order_id', 'transaction_id', 'receipt_id', 'booking_id'},
    'staffing': {'headcount', 'staff_count', 'scheduled_headcount', 'paid_hours', 'staffing'},
}
MAPPING = {'timestamp': 'timestamp_column', 'time': 'time_column', 'quantity': 'quantity_column', 'location': 'location_column'}
SENSITIVE = re.compile(r'(?:^|_)(?:name|email|e_mail|phone|address|ssn|dob|birth|employee|staff_id|worker_id|customer_id|client_id|credit_card|salary|wage|payroll)(?:_|$)')
ISO_DATE = r'\d{4}-\d{2}-\d{2}(?:(?:T| )\d{2}:\d{2}.*)?'


class ColumnProfile(BaseModel):
    name: str
    kind: str
    missing: int
    zeros: int | None
    sensitive: bool
    negative: int | None = None
    outliers: int | None = None
    non_numeric: int | None = None
    earliest: str | None = None
    latest: str | None = None
    temporal_resolution: str | None = None
    observed_days: int | None = None


class DatasetProfile(BaseModel):
    filename: str
    sha256: str
    worksheets: list[str]
    sheet: str | None
    rows: int
    columns: list[ColumnProfile]
    suggested_mapping: dict[str, str]
    duplicate_rows: int
    preview: list[dict[str, str | None]]
    notes: list[str]


def profile_upload(name: str, content: bytes, sheet: str | None = None) -> DatasetProfile:
    table, worksheets, selected = read_upload(name, content, dtype=str, sheet=sheet)
    if table.empty:
        raise ValueError('This table contains a header and no data records.')
    profiles, candidates = [], {}
    preview = table.head(5).astype(object).where(table.head(5).notna(), None).to_dict('records')
    notes = ['Missing fields and observed zeros are counted separately. Duplicate rows and potential outliers are retained.',
             'Confirm what one row represents, the demand unit, timezone and completeness of capture before preparing a forecast.']
    for name_in_file, series in table.items():
        header = re.sub(r'[^a-z0-9]+', '_', re.sub(r'(?<=[a-z])(?=[A-Z])', '_', name_in_file).lower()).strip('_')
        kind = next((key for key, names in KINDS.items() if header in names), 'unclassified')
        values = series.dropna().astype(str).str.strip()
        observed = values[values.ne('')]
        iso = observed.str.fullmatch(ISO_DATE) if len(observed) else observed.astype(bool)
        if kind == 'unclassified' and len(observed) and iso.all():
            kind = 'possible timestamp'
        sensitive = bool(SENSITIVE.search(header) or kind in {'wage', 'employee'} or observed.str.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+').any())
        column = ColumnProfile(name=name_in_file, kind=kind, sensitive=sensitive, missing=len(series)-len(observed), zeros=None)
        if kind in {'timestamp', 'possible timestamp'} and iso.any():
            source_dates = observed[iso]
            zoned = source_dates.str.contains(r'(?:[Zz]|[+-]\d{2}:?\d{2})$')
            dates = pd.Series(dtype='datetime64[ns]')
            if zoned.any() and not zoned.all():
                notes.append(f'{name_in_file} mixes timezone-aware and local timestamps. Confirm their meaning before comparing historical dates.')
            else:
                dates = pd.to_datetime(source_dates, format='ISO8601', errors='coerce', utc=bool(zoned.all())).dropna()
            if len(dates):
                column.temporal_resolution = 'calendar date' if source_dates.str.len().eq(10).all() else 'timestamp'
                column.observed_days = dates.dt.normalize().nunique()
                column.earliest, column.latest = dates.min().isoformat(), dates.max().isoformat()
                if not iso.all() or len(dates) < len(observed):
                    notes.append(f'Date bounds for {name_in_file} cover parseable ISO values only.')
            if not dates.empty and len(dates) == len(table) and len(dates.unique()) < len(dates):
                notes.append(f'{name_in_file} repeats across records. Confirm the row key before aggregation.')
        if kind in {'quantity', 'wage', 'cost', 'staffing', 'unclassified'}:
            numeric = pd.to_numeric(observed, errors='coerce').replace([np.inf, -np.inf], np.nan).dropna()
            if kind != 'unclassified' or (len(numeric) and len(numeric) == len(observed)):
                if kind == 'unclassified':
                    column.kind = 'numeric'
                column.zeros, column.negative = int(numeric.eq(0).sum()), int(numeric.lt(0).sum())
                column.non_numeric = len(observed) - len(numeric)
                if len(numeric) >= 8:
                    q1, q3 = numeric.quantile([.25, .75])
                    span = q3 - q1
                    column.outliers = int((numeric.lt(q1 - 1.5 * span) | numeric.gt(q3 + 1.5 * span)).sum())
                if column.non_numeric:
                    notes.append(f'{name_in_file} contains nonnumeric or nonfinite entries. Check units and formatting.')
        if kind in MAPPING:
            candidates.setdefault(MAPPING[kind], []).append(name_in_file)
        profiles.append(column)
        for row in preview:
            if row[name_in_file] is not None:
                row[name_in_file] = '[hidden]' if sensitive else str(row[name_in_file])[:160]
    suggestions = {k: options[0] for k, options in candidates.items() if len(options) == 1}
    if any(len(v) > 1 for v in candidates.values()):
        notes.append('Multiple columns could fill a mapping role. Select the intended column explicitly.')
    if not suggestions.get('timestamp_column'):
        notes.append('Choose the business event timestamp before preparing time-series demand.')
    if len(worksheets) > 1:
        notes.append('This profile covers the selected worksheet only. Sheets have not been joined.')
    return DatasetProfile(filename=name, sha256=sha256(content).hexdigest(), worksheets=worksheets,
                          sheet=selected, rows=len(table), columns=profiles, suggested_mapping=suggestions,
                          duplicate_rows=int(table.duplicated().sum()), preview=preview, notes=notes)


class MappingMessage(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    sheet: str | None = Field(default=None, max_length=31)
    revision: int = Field(ge=0)


def interpret_mapping(message: str, columns: list[str]) -> tuple[str, str]:
    """Accept one explicit statement identifying a source column and its meaning."""
    statement = message.strip().rstrip('.').strip()
    for col in sorted(columns, key=len, reverse=True):
        match = re.fullmatch(r'(?:the\s+)?["`\']?' + re.escape(col) + r'["`\']?(?:\s+column)?\s+(?:means|is|represents)\s+(.+)', statement, re.I)
        if not match:
            continue
        meaning = match[1].lower()
        options = {
            'timestamp_column': r'(?:the )?(?:(?:order|booking|transaction|event) (?:timestamp|date|datetime)|when (?:the )?(?:customer placed the order|order was placed|booking was made))',
            'quantity_column': r'(?:the )?(?:number of (?:products|items|units) sold|units sold|quantity sold|demand units)',
            'location_column': r'(?:the )?(?:store|site|location)(?: (?:identifier|id|name))?',
            'time_column': r'(?:the )?(?:order|booking|transaction|event) time(?: of day)?',
        }
        for role, expression in options.items():
            if re.fullmatch(expression, meaning):
                return role, col
    raise ValueError('Name one exact column and its meaning, such as “Quantity is the number of products sold.”')


class UploadBodyLimit:
    """Bound multipart bytes while streaming, before the form parser spools full files."""
    def __init__(self, app, max_body=MAX_BYTES + 64 * 1024):
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope, receive, send):
        if (scope['type'] != 'http' or scope['method'] != 'POST' or
                not re.fullmatch(r'/api/(?:raw-datasets|datasets|workspaces/[^/]+/files)/?', scope['path'])):
            return await self.app(scope, receive, send)
        message = 'The upload exceeds the file and multipart size limit.'
        length = dict(scope['headers']).get(b'content-length', b'')
        if length.isdigit() and (len(length) > 12 or int(length) > self.max_body):
            return await JSONResponse({'detail': message}, status_code=413)(scope, receive, send)
        count = 0

        async def limited_receive():
            nonlocal count
            event = await receive()
            count += len(event.get('body', b''))
            if count > self.max_body:
                # MultiPartParser closes partially spooled files on this exception.
                raise MultiPartException(message)
            return event

        async def limited_send(event):
            if count > self.max_body and event['type'] == 'http.response.start':
                event = {**event, 'status': 413}
            await send(event)

        return await self.app(scope, limited_receive, limited_send)


def install_files(app, access, store):
    app.add_middleware(UploadBodyLimit)
    with store.transaction() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS intake_files (
            id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            filename TEXT NOT NULL, content BLOB NOT NULL, fingerprint TEXT NOT NULL)''')
        conn.execute('''CREATE TABLE IF NOT EXISTS intake_file_mappings (
            file_id TEXT NOT NULL REFERENCES intake_files(id) ON DELETE CASCADE, sheet TEXT NOT NULL,
            revision INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY(file_id,sheet,revision))''')

    def load(workspace_id, file_id, request):
        access.require(actor(request), workspace_id)
        with store.transaction(write=False) as conn:
            row = conn.execute('SELECT filename,content FROM intake_files WHERE workspace_id=? AND id=?', (workspace_id, file_id)).fetchone()
        if row is None:
            raise HTTPException(404, 'Attachment not found in this workspace.')
        return row

    def inspect(name, content, sheet):
        try:
            return profile_upload(name, content, sheet)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def current_mapping(conn, file_id, sheet):
        row = conn.execute('SELECT revision,body FROM intake_file_mappings WHERE file_id=? AND sheet=? ORDER BY revision DESC LIMIT 1', (file_id, sheet or '')).fetchone()
        return {'mapping_revision': row[0], 'confirmed_mapping': json.loads(row[1])} if row else {'mapping_revision': 0, 'confirmed_mapping': {}}

    @app.post('/api/workspaces/{workspace_id}/files', status_code=201)
    async def add_file(workspace_id: str, request: Request, file: UploadFile = File(...), sheet: str | None = None):
        access.require(actor(request), workspace_id)
        try:
            validate_content_type(file.filename or '', file.content_type)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, 'File exceeds the 25 MB limit.')
        result = await run_in_threadpool(inspect, file.filename or '', data, sheet)
        identifier = uuid4().hex
        with store.transaction() as conn:
            access.require(actor(request), workspace_id)
            conn.execute('INSERT INTO intake_files VALUES(?,?,?,?,?)', (identifier, workspace_id, result.filename, data, result.sha256))
        return {'id': identifier, **result.model_dump(), 'mapping_revision': 0, 'confirmed_mapping': {}}

    @app.get('/api/workspaces/{workspace_id}/files')
    def list_files(workspace_id: str, request: Request):
        access.require(actor(request), workspace_id)
        with store.transaction(write=False) as conn:
            rows = conn.execute('SELECT id,filename,fingerprint AS sha256 FROM intake_files WHERE workspace_id=? ORDER BY rowid DESC', (workspace_id,)).fetchall()
        return {'files': [dict(row) for row in rows]}

    @app.get('/api/workspaces/{workspace_id}/files/{file_id}/original')
    def original(workspace_id: str, file_id: str, request: Request):
        _, data = load(workspace_id, file_id, request)
        return Response(content=data, media_type='application/octet-stream', headers={'Content-Disposition': 'attachment', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/workspaces/{workspace_id}/files/{file_id}')
    def get_file(workspace_id: str, file_id: str, request: Request, sheet: str | None = None):
        name, data = load(workspace_id, file_id, request)
        result = inspect(name, data, sheet)
        with store.transaction() as conn:
            mapping = current_mapping(conn, file_id, result.sheet)
        return {'id': file_id, **result.model_dump(), **mapping}

    @app.post('/api/workspaces/{workspace_id}/files/{file_id}/mapping')
    def confirm_mapping(workspace_id: str, file_id: str, request: Request, payload: MappingMessage):
        name, data = load(workspace_id, file_id, request)
        result = inspect(name, data, payload.sheet)
        try:
            key, col = interpret_mapping(payload.message, [c.name for c in result.columns])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with store.transaction() as conn:
            access.require(actor(request), workspace_id)
            saved = current_mapping(conn, file_id, result.sheet)
            if saved['mapping_revision'] != payload.revision:
                raise HTTPException(409, 'The mapping changed. Reload this worksheet before confirming.')
            mapping = {**saved['confirmed_mapping'], key: col}
            if len(set(mapping.values())) != len(mapping):
                raise HTTPException(422, 'One source column cannot fill two mapping roles.')
            revision = payload.revision + 1
            conn.execute('INSERT INTO intake_file_mappings VALUES(?,?,?,?)', (file_id, result.sheet or '', revision, json.dumps(mapping)))
        return {'mapping_revision': revision, 'confirmed_mapping': mapping}
