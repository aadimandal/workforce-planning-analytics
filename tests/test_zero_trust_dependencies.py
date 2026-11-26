"""Bounded version and entry-point checks for quarantined research runtimes."""
from importlib import metadata
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from examples import research_runtime_security as policy


@pytest.mark.parametrize('version', ['0.0.0', '5.29.5', '6.30.0rc1', '6.31.1', '6.33.4',
                                      '6.33.6rc1', '7.36.2.dev1', '7.36.2+unknown', 'invalid', None])
def test_affected_or_unverified_protobuf_version_is_refused(version):
    assert not policy.safe_protobuf_version(version)


@pytest.mark.parametrize('version', ['5.29.6', '6.33.5', '6.33.6', '7.36.2'])
def test_advisory_patched_versions_satisfy_the_specific_exclusion(version):
    assert policy.safe_protobuf_version(version)


def test_active_supported_protobuf_matches_distribution_metadata():
    result = policy.require_safe_protobuf_runtime()
    assert result == {'protobuf': metadata.version('protobuf')}


@pytest.mark.parametrize('module_version,module_path', [('6.31.1', '/different/protobuf.py'),
                                                       ('6.33.6', '/different/protobuf.py')])
def test_active_module_cannot_disagree_with_metadata(monkeypatch, tmp_path, module_version, module_path):
    distribution = SimpleNamespace(version='6.33.6', locate_file=lambda _: tmp_path/'expected.py')
    monkeypatch.setattr(policy.metadata, 'distribution', lambda _: distribution)
    monkeypatch.setattr(policy, 'import_module', lambda _: SimpleNamespace(__version__=module_version,
                                                                         __file__=module_path))
    with pytest.raises(RuntimeError, match='disagrees'):
        policy.require_safe_protobuf_runtime()


@pytest.mark.parametrize('ortools,protobuf,requirements', [
    ('9.14.6206', '6.33.6', ['protobuf<6.32,>=6.31.1']),
    ('9.15.6755', '7.36.2', ['protobuf<6.34,>=6.33.1']),
    ('9.15.6755', '6.33.6', ['protobuf<6.32,>=6.31.1']),
    ('9.15.6755', '6.33.6', []),
])
def test_research_requires_tested_pair_and_compatible_declared_bounds(monkeypatch, ortools, protobuf, requirements):
    monkeypatch.setattr(policy, 'require_safe_protobuf_runtime', lambda: {'protobuf': protobuf})
    monkeypatch.setattr(policy, '_active_distribution', lambda *_: (SimpleNamespace(requires=requirements), ortools))
    with pytest.raises(RuntimeError):
        policy.require_safe_research_runtime()


def test_supported_research_pair_has_compatible_declared_bounds(monkeypatch):
    monkeypatch.setattr(policy, 'require_safe_protobuf_runtime', lambda: {'protobuf': '6.33.6'})
    monkeypatch.setattr(policy, '_active_distribution', lambda *_: (
        SimpleNamespace(requires=['protobuf<6.34,>=6.33.1', 'numpy>=2.0.2']), '9.15.6755'))
    assert policy.require_safe_research_runtime() == {'ortools': '9.15.6755', 'protobuf': '6.33.6'}


def test_patched_protobuf_enforces_a_small_declared_any_depth_limit():
    from copy import deepcopy
    from google.protobuf import any_pb2, json_format, wrappers_pb2

    # Two harmless messages exercise the recursion control without constructing
    # a large input or exhausting the interpreter's recursion stack.
    value = {'@type': 'type.googleapis.com/google.protobuf.Any',
             'value': {'@type': 'type.googleapis.com/google.protobuf.StringValue', 'value': 'synthetic'}}
    with pytest.raises(json_format.ParseError, match='[Dd]eep|recursion'):
        json_format.ParseDict(deepcopy(value), any_pb2.Any(), max_recursion_depth=1)
    result = json_format.ParseDict(deepcopy(value), any_pb2.Any(), max_recursion_depth=4)
    assert result.type_url == 'type.googleapis.com/google.protobuf.Any'


@pytest.mark.parametrize('module', [
    'edelman_research_adaptive', 'edelman_research_inrc2_flow', 'edelman_breakthrough_external_inrc',
    'edelman_breakthrough_external_cpsat', 'edelman_studio_external_kaho',
])
def test_legacy_protobuf_shadow_is_blocked_before_research_entrypoint(module, tmp_path):
    # A harmless metadata/module stub reproduces accidental cache shadowing.
    # It contains only a version constant, no parser or executable input.
    package = tmp_path/'google'/'protobuf'
    package.mkdir(parents=True)
    (package/'__init__.py').write_text('__version__ = "6.31.1"\n')
    metadata_dir = tmp_path/'protobuf-6.31.1.dist-info'
    metadata_dir.mkdir()
    (metadata_dir/'METADATA').write_text('Metadata-Version: 2.1\nName: protobuf\nVersion: 6.31.1\n')
    root = Path(__file__).resolve().parents[1]
    environment = {key: os.environ[key] for key in ('PATH', 'SYSTEMROOT', 'TEMP', 'TMP', 'TMPDIR') if key in os.environ}
    environment.update(PYTHONPATH=os.pathsep.join((str(tmp_path), str(root), str(root/'src'))),
                       PYTHONNOUSERSITE='1', OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1',
                       WPA_CHAT_PROVIDER='disabled', WPA_GEMINI_ENABLED='0')
    result = subprocess.run([sys.executable, '-m', 'examples.'+module, '--help'], cwd=root,
                            env=environment, capture_output=True, text=True, timeout=15, check=False)
    assert result.returncode != 0, 'A quarantined entry point executed.'
    assert 'quarantined by the CVE-2026-0994 policy' in result.stderr, 'Entry point did not enforce the runtime policy.'
