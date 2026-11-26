"""Reject quarantined protobuf and unvalidated OR-Tools research runtimes.

This checks the active local installation, not uploaded content. It is neither
package-signature verification nor a boundary against a privileged local user.
"""
from importlib import import_module, metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.version import InvalidVersion, Version


TESTED_ORTOOLS = "9.15.6755"
TESTED_RESEARCH_PROTOBUF = "6.33.6"


def safe_protobuf_version(value):
    """CVE-2026-0994 exclusion, including prerelease/unknown version refusal."""
    try:
        version = Version(value)
    except (InvalidVersion, TypeError):
        return False
    if version.is_prerelease or version.is_devrelease or version.local is not None:
        return False
    return version >= Version("5.29.6") and not (
        Version("6.30.0rc1") <= version < Version("6.33.5"))


def _active_distribution(name, module_name, relative_module):
    try:
        distribution = metadata.distribution(name)
    except metadata.PackageNotFoundError as error:
        raise RuntimeError(f"The supported environment requires {name}.") from error
    module = import_module(module_name)
    version = getattr(module, "__version__", None)
    expected_path = Path(distribution.locate_file(relative_module)).resolve()
    actual_path = Path(getattr(module, "__file__", "")).resolve()
    if version != distribution.version or actual_path != expected_path:
        raise RuntimeError(f"The active {name} module disagrees with its installed package metadata.")
    return distribution, version


def require_safe_protobuf_runtime():
    """Fail closed if an old cache shadows the release's protobuf installation."""
    distribution, version = _active_distribution(
        "protobuf", "google.protobuf", "google/protobuf/__init__.py")
    if not safe_protobuf_version(version):
        raise RuntimeError("This protobuf runtime is quarantined by the CVE-2026-0994 policy. "
                           "Use the supported isolated release or patched research environment.")
    return {"protobuf": version}


def require_safe_research_runtime():
    """Allow only the compatible pair actually validated for current research."""
    result = require_safe_protobuf_runtime()
    distribution, version = _active_distribution("ortools", "ortools", "ortools/__init__.py")
    if version != TESTED_ORTOOLS or result["protobuf"] != TESTED_RESEARCH_PROTOBUF:
        raise RuntimeError("The OR-Tools research runtime is quarantined or has not been validated. "
                           "Install the pinned patched research constraints in a separate environment.")
    requirements = [Requirement(value) for value in distribution.requires or ()]
    protobuf_rules = [rule for rule in requirements if rule.name.lower().replace("_", "-") == "protobuf"
                      and (rule.marker is None or rule.marker.evaluate())]
    if not protobuf_rules or not all(Version(result["protobuf"]) in rule.specifier for rule in protobuf_rules):
        raise RuntimeError("The active protobuf version violates OR-Tools' declared dependency bounds.")
    return {"ortools": version, **result}
