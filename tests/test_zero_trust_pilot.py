"""Actual profile startup, protected-state failures and one canonical workflow."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize('scenario',['attestation','scope','ambiguity','expiry','privacy','deadline','workflow'])
def test_actual_pilot_profile_fails_closed_and_preserves_business_state(tmp_path,scenario):
    root=Path(__file__).resolve().parents[1]
    environment={key:os.environ[key] for key in ('PATH','SYSTEMROOT','SystemRoot','TEMP','TMP','TMPDIR') if key in os.environ}
    environment.update(PYTHONPATH=str(root/'src'),WORKFORCE_AI_DB=str(tmp_path/'pilot.sqlite'),WPA_BUSINESS_PILOT='1',
        WPA_CHAT_PROVIDER='disabled',WPA_GEMINI_ENABLED='1',WPA_GEMINI_FREE_TIER_VERIFIED='1',
        WPA_GEMINI_API_KEY='SYNTHETIC-PILOT-CANARY',WPA_SECURITY_TEST_CANARY='SYNTHETIC-PILOT-CANARY',
        OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    result=subprocess.run([sys.executable,str(root/'tests/zero_trust_pilot_probe.py'),scenario],cwd=root,
                          env=environment,capture_output=True,text=True,timeout=60)
    diagnostic=tmp_path/(scenario+'-diagnostic.log')
    if result.returncode:
        diagnostic.write_text(result.stderr[-12000:],encoding='utf-8')
    assert result.returncode==0,f'Protected pilot scenario {scenario} failed; synthetic diagnostic retained at {diagnostic}; output withheld.'
    receipt=json.loads(result.stdout)
    assert receipt=={'scenario':scenario,'passed':True,'network_attempts':0}


def test_pilot_startup_refuses_existing_unmarked_database_without_changes(tmp_path,monkeypatch):
    from backend.persistence import LocalStore
    from backend.pilot_profile import preflight_database
    path=tmp_path/'unmarked'/'owner.sqlite'
    LocalStore(path)
    before=sha256(path.read_bytes()).hexdigest()
    monkeypatch.setenv('WPA_BUSINESS_PILOT','1');monkeypatch.setenv('WORKFORCE_AI_DB',str(path))
    with pytest.raises(RuntimeError,match='non-pilot'):
        preflight_database()
    assert sha256(path.read_bytes()).hexdigest()==before


def test_provider_dotenv_cannot_late_switch_database_or_profile(tmp_path,monkeypatch):
    from backend.chat.providers import load_env_file
    from backend.pilot_profile import startup_profile_values
    path=tmp_path/'synthetic.env'
    path.write_text('WPA_BUSINESS_PILOT=1\nWORKFORCE_AI_DB=/synthetic/not-opened.sqlite\nPATH=/not-used\nWPA_CHAT_MODEL=synthetic-local\n')
    for name in ('WPA_BUSINESS_PILOT','WORKFORCE_AI_DB','WPA_CHAT_MODEL'):
        monkeypatch.setenv(name,os.environ.get(name,''))
        monkeypatch.delenv(name,raising=False)
    previous_path=os.environ.get('PATH')
    assert startup_profile_values(path)=={'WPA_BUSINESS_PILOT':'1','WORKFORCE_AI_DB':'/synthetic/not-opened.sqlite'}
    load_env_file(path)
    assert 'WPA_BUSINESS_PILOT' not in os.environ and 'WORKFORCE_AI_DB' not in os.environ
    assert os.environ.get('PATH')==previous_path
    assert os.environ['WPA_CHAT_MODEL']=='synthetic-local'


def test_marked_pilot_database_cannot_be_opened_in_unprotected_mode(tmp_path,monkeypatch):
    from backend.persistence import LocalStore
    from backend.pilot_profile import APPLICATION_ID, preflight_database
    path=tmp_path/'marked'/'pilot.sqlite'
    db=LocalStore(path)
    with db.transaction() as connection:
        connection.execute(f'PRAGMA application_id={APPLICATION_ID}')
    before=sha256(path.read_bytes()).hexdigest()
    monkeypatch.setenv('WORKFORCE_AI_DB',str(path));monkeypatch.setenv('WPA_BUSINESS_PILOT','0')
    monkeypatch.setenv('WPA_DECISION_STUDIO_ONLY','0')
    with pytest.raises(RuntimeError,match='downgrade'):
        preflight_database()
    assert sha256(path.read_bytes()).hexdigest()==before
