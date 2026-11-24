from hashlib import sha256
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
import pytest

from backend.main import app
from backend.dataset_profile import interpret_mapping, profile_upload
from planning_engine.run_export import with_run_metadata
from tabular_input import read_upload


CSV = ('timestamp,store_id,Quantity,email\n'
       '2026-01-01T09:00:00,001,0,synthetic@example.test\n'
       '2026-01-01T09:00:00,001,0,synthetic@example.test\n'
       '2026-01-02T09:00:00,NA,,\n').encode()


def workbook():
    book = Workbook()
    book.active.title = 'Sales'
    book.active.append(['date', 'count'])
    book.active.append(['2026-01-01', 18])
    second = book.create_sheet('Demand')
    second.append(['Quantity', 'location_id'])
    second.append([0, '001'])
    return book


def as_bytes(book):
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_profile_preserves_raw_semantics_and_masks_likely_personal_fields():
    data = profile_upload('orders.csv', CSV)
    columns = {c.name: c for c in data.columns}
    assert (data.rows, data.duplicate_rows) == (3, 1)
    assert (columns['Quantity'].zeros, columns['Quantity'].missing) == (2, 1)
    assert data.suggested_mapping == {'timestamp_column': 'timestamp', 'location_column': 'store_id', 'quantity_column': 'Quantity'}
    assert data.sha256 == sha256(CSV).hexdigest()
    assert data.preview[0]['store_id'] == '001' and data.preview[2]['store_id'] == 'NA'
    assert data.preview[0]['email'] == '[hidden]' and data.preview[2]['Quantity'] is None
    assert columns['timestamp'].earliest == '2026-01-01T09:00:00' and columns['timestamp'].observed_days == 2
    assert data.sha256 != profile_upload('orders.csv', CSV + b'\n').sha256
    assert columns['Quantity'].outliers is None  # No claim from two numeric observations.


def test_ambiguous_mapping_and_unresolved_units_remain_visible():
    profile = profile_upload('sales.csv', b'timestamp,order_date,qty\n2026-01-03,2026-01-01,3 lb\n')
    assert 'timestamp_column' not in profile.suggested_mapping
    assert profile.columns[-1].non_numeric == 1
    assert any('units' in n for n in profile.notes)
    assert interpret_mapping('The timestamp column is when the customer placed the order.', ['timestamp']) == ('timestamp_column', 'timestamp')
    with pytest.raises(ValueError):
        interpret_mapping('Quantity means wage', ['Quantity'])


def test_sheets_original_bytes_and_mapping_revision_are_scoped():
    client = TestClient(app)
    wid = client.post('/api/workspaces').json()['id']
    path = '/api/workspaces/' + wid + '/files'
    data = as_bytes(workbook())
    response = client.post(path, files={'file': ('synthetic.xlsx', data)})
    assert response.status_code == 201, response.text
    profile = response.json()
    assert profile['worksheets'] == ['Sales', 'Demand'] and profile['sheet'] == 'Sales'
    item = path + '/' + profile['id']
    assert client.get(path).json()['files'][0]['sha256'] == sha256(data).hexdigest()
    assert client.get(item + '/original').content == data
    other = client.post('/api/workspaces').json()['id']
    foreign = '/api/workspaces/' + other + '/files/' + profile['id']
    assert client.get(foreign).status_code == client.get(foreign + '/original').status_code == 404
    assert TestClient(app).get(item).status_code == 404
    payload = {'sheet': 'Demand', 'revision': 0, 'message': 'Quantity is the number of products sold.'}
    assert client.post(foreign + '/mapping', json=payload).status_code == 404
    assert client.post(item + '/mapping', json=payload).json() == {'mapping_revision': 1, 'confirmed_mapping': {'quantity_column': 'Quantity'}}
    assert client.post(item + '/mapping', json=payload).status_code == 409
    assert client.get(item).json()['confirmed_mapping'] == {}
    selected = client.get(item, params={'sheet': 'Demand'}).json()
    assert selected['confirmed_mapping'] == {'quantity_column': 'Quantity'} and selected['preview'][0]['location_id'] == '001'
    assert client.get(item, params={'sheet': 'Unknown'}).status_code == 422


@pytest.mark.parametrize(('name', 'body'), [('orders.csv', b'a,a\n1,2'), ('../orders.csv', CSV), ('orders.xlsx', b'invalid'),
    ('orders.csv', b'a,b\n1,2,3\n'), ('orders.csv', b'\x00UTF16'), ('orders.csv', b'a,b\n"missing quote'), ('orders.xls', CSV)])
def test_malformed_or_unsupported_source_rejected(name, body):
    with pytest.raises(ValueError):
        read_upload(name, body)


def test_workbook_preflight_checks_every_sheet_and_dimensions():
    book = workbook()
    book['Demand']['A2'] = '=1+2'
    with pytest.raises(ValueError, match='values-only'):
        read_upload('sales.xlsx', as_bytes(book), sheet='Sales')
    book = workbook()
    book['Demand'].cell(100_002, 1, 5)
    with pytest.raises(ValueError, match='dimension|limit'):
        read_upload('sales.xlsx', as_bytes(book))


def test_export_tables_keys_and_values_are_literal_text():
    source = as_bytes(Workbook())
    result = with_run_metadata(source, {'id': '=1+1', '=2+2': '=3+3'}, {'=4+4': '=5+5'}, {'Policy': [{'=6+6': '=7+7'}]})
    book = load_workbook(BytesIO(result), data_only=False)
    for sheet in ('Planning run', 'Summary', 'Policy'):
        for row in book[sheet].iter_rows():
            for cell in row:
                assert cell.data_type == 's'
    assert book['Policy']['A2'].value == '=7+7'


def test_body_size_is_checked_before_spooling_on_length_and_stream():
    from backend.dataset_profile import UploadBodyLimit
    from fastapi import FastAPI, File, UploadFile
    local = FastAPI()
    local.add_middleware(UploadBodyLimit, max_body=250)

    @local.post('/api/raw-datasets')
    async def receive_file(file: UploadFile = File(...)):
        return len(await file.read())

    client = TestClient(local)
    assert client.post('/api/raw-datasets', files={'file': ('table.csv', b'x'*300)}).status_code == 413
    def chunks():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="table.csv"\r\n\r\n'
        yield b'x'*300
        yield b'\r\n--x--\r\n'
    response = client.post('/api/raw-datasets', content=chunks(), headers={'Content-Type': 'multipart/form-data; boundary=x'})
    assert response.status_code == 413


def test_csv_quotes_and_safe_dimensions_preserve_multiline_data():
    source = b'id,remarks\r\n001,"two, local\nrows and ""quotes"""\r\n'
    table, *_ = read_upload('comments.csv', source)
    assert table.loc[0, 'remarks'] == 'two, local\nrows and "quotes"'
    with pytest.raises(ValueError, match='column'):
        read_upload('too-wide.csv', b'header\n' + b'x,' * 256 + b'x')


def test_profiled_worksheet_mapping_becomes_explicitly_activated_demand():
    client = TestClient(app)
    wid = client.post('/api/workspaces').json()['id']
    path = '/api/workspaces/' + wid
    book = workbook()
    sheet = book.create_sheet('Orders')
    sheet.append(['when', 'branch', 'units'])
    sheet.append(['2026-01-05 08:00:00', '001', 3])
    profiled = client.post(path + '/files', params={'sheet': 'Orders'}, files={'file': ('orders.xlsx', as_bytes(book))}).json()
    item = path + '/files/' + profiled['id']
    phrases = ['When is the order timestamp.', 'Branch is the store identifier.', 'Units is units sold.']
    for rev, message in enumerate(phrases):
        response = client.post(item + '/mapping', json={'message': message, 'revision': rev, 'sheet': 'Orders'})
        assert response.status_code == 200, response.text
    mapping = client.get(item, params={'sheet': 'Orders'}).json()['confirmed_mapping']
    content = client.get(item + '/original').content
    uploaded = client.post('/api/raw-datasets', params={'workspace_id': wid, 'sheet': 'Orders'}, files={'file': ('orders.xlsx', content)}).json()
    config = client.get('/api/config/default').json()
    candidate = client.post('/api/datasets/map', json={'raw_id': uploaded['id'], 'workspace_id': wid,
        'candidate_revision': uploaded['candidate_revision'], 'config': config, **mapping}).json()
    assert candidate['locations'] == ['001'] and sum(row['demand_units'] for row in candidate['preview']) == 3
    assert client.get(path).json()['active'] is None
    activated = client.post(path + '/activate', json={'dataset_id': candidate['id'], 'config': config})
    assert activated.status_code == 200 and activated.json()['active'] == candidate['id']
