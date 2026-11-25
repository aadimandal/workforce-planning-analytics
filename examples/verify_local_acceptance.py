"""Run the teammate acceptance gate with a private temporary database."""
from argparse import ArgumentParser
from contextlib import contextmanager
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx


ROOT = Path(__file__).resolve().parents[1]


def npm():
    command = shutil.which('npm.cmd' if os.name=='nt' else 'npm')
    if not command:
        raise RuntimeError('Install Node.js 24 and put npm on PATH.')
    return command


def local_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        return listener.getsockname()[1]


@contextmanager
def server(port, env, directory):
    with (directory/'server.log').open('ab') as log:
        process = subprocess.Popen([sys.executable,'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port',str(port)],
                                   cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            until = monotonic()+40
            while monotonic()<until:
                if process.poll() is not None:
                    raise RuntimeError((directory/'server.log').read_text(encoding='utf-8',errors='replace')[-4000:])
                try:
                    if httpx.get(f'http://127.0.0.1:{port}/api/health',timeout=1,trust_env=False).is_success:
                        break
                except (httpx.RequestError,OSError):
                    sleep(.2)
            else:
                raise RuntimeError('The local server did not become ready in 40 seconds.')
            yield
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def acceptance(args, directory):
    npm_command = npm()
    node = subprocess.check_output(['node','--version'],text=True).strip()
    if sys.version_info[:2]!=(3,12) or not node.startswith('v24.'):
        raise RuntimeError('Run this gate with Python 3.12 and Node.js 24.')
    subprocess.run([sys.executable,'-m','pip','check'],check=True)
    ZoneInfo('America/Indiana/Indianapolis')
    env = {**os.environ,'WPA_CHAT_PROVIDER':'disabled','OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1',
           'WORKFORCE_AI_DB':str(directory/'synthetic.sqlite')}
    if not args.use_built_assets:
        subprocess.run([npm_command,'--prefix','frontend','run','build'],cwd=ROOT,env=env,check=True)
    port = local_port()
    with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=25,trust_env=False) as client:
        with server(port,env,directory):
            home = client.get('/')
            home.raise_for_status()
            if 'Workforce AI' not in home.text or '<script type="module"' not in home.text:
                raise RuntimeError('Expected the built Workforce AI frontend at the root URL.')
            workspace = client.post('/api/workspaces',json={'name':'Synthetic acceptance workspace'}).raise_for_status().json()['id']
            reply = client.post('/api/chat',json={'workspace_id':workspace,'message':'Last week'}).raise_for_status().json()
            if reply['engine']!='rules' or reply['source_evidence']['scope']['period']!='2026-04-20 to 2026-04-26':
                raise RuntimeError('Expected the offline historical fallback for the frozen sample.')
            frozen = client.post('/api/chat',json={'workspace_id':workspace,'message':'How many staff do I need Monday?'}).raise_for_status().json()
            workbook = client.get(frozen['download_url']).raise_for_status().content
            if not workbook.startswith(b'PK') or not (directory/'synthetic.sqlite').is_file():
                raise RuntimeError('Expected a local database and a verified XLSX download.')
        with server(port,env,directory):
            client.get('/api/workspaces/'+workspace).raise_for_status()
            if client.get(frozen['download_url']).raise_for_status().content!=workbook:
                raise RuntimeError('Workbook changed across restart.')
    ollama = 'disabled rules fallback checked'
    if args.ollama:
        address = urlsplit(args.ollama)
        if address.scheme!='http' or address.hostname not in {'localhost','127.0.0.1','::1'} or address.path not in {'','/'} or address.username or address.password or address.query or address.fragment:
            raise ValueError('Use a loopback Ollama URL such as http://127.0.0.1:11434.')
        data = httpx.get(args.ollama.rstrip('/')+'/api/version',timeout=4,trust_env=False).raise_for_status().json()
        ollama = f'loopback version endpoint returned {data["version"]}; application ran in rules mode'
    test_files = ('tests/test_adaptive_api.py','tests/test_workforce_management.py','tests/test_workforce_changes.py','tests/test_autonomous_chat.py')
    test_env = {**env,'WORKFORCE_AI_DB':str(directory/'integration.sqlite')}
    subprocess.run([sys.executable,'-m','pytest','-q',*test_files],cwd=ROOT,env=test_env,check=True)
    return {'os':platform.platform(),'python':platform.python_version(),'node':node,'sqlite':sqlite3.sqlite_version,
            'packages':{name:version(name) for name in ('fastapi','numpy','pandas','scipy','openpyxl')},'ollama':ollama,
            'checks':['dependencies','backend startup','production frontend','SQLite creation','historical fallback',
                      'workbook recovery after restart','canonical forecast','anonymous and named schedules','hard budgets',
                      'approval','availability change','protected revision']}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--use-built-assets',action='store_true',help='Use an already built frontend/dist directory.')
    parser.add_argument('--ollama',help='Optionally check the live version endpoint on a loopback Ollama server.')
    args = parser.parse_args()
    with TemporaryDirectory(prefix='workforce-acceptance-') as temporary:
        print(json.dumps(acceptance(args,Path(temporary)),indent=2))


if __name__=='__main__':
    main()
