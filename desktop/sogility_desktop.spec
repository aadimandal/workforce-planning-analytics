# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for the Sogility Staffing Planner desktop app.
# Build with:  pyinstaller --noconfirm --clean desktop/sogility_desktop.spec
# (or use desktop/build_macos.sh / desktop/build_windows.ps1)
import ast
import hashlib
import importlib.util
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent
APP_NAME = "Sogility Staffing Planner"
APP_VERSION = (ROOT / "VERSION").read_text().strip()
BUNDLE_ID = "com.sogility.staffingplanner"

# Keep in sync with PAYLOAD_ITEMS in sogility_desktop.py.
PAYLOAD_ITEMS = ("app", "src", "samples", ".streamlit", "VERSION")
SKIP_PARTS = {"__pycache__", ".DS_Store"}

# ---------------------------------------------------------------------------
# 1. Application payload: shipped as plain source/data files and copied to a
#    writable per-user workspace at first launch (see sogility_desktop.py).
# ---------------------------------------------------------------------------
datas, payload_files = [], []
for name in PAYLOAD_ITEMS:
    src = ROOT / name
    files = [src] if src.is_file() else sorted(p for p in src.rglob("*") if p.is_file()) if src.is_dir() else []
    for f in files:
        if SKIP_PARTS & set(f.parts) or f.suffix == ".pyc":
            continue
        rel = f.relative_to(ROOT)
        datas.append((str(f), str(Path("payload") / rel.parent)))
        payload_files.append(f)

# Build fingerprint -> workspace is refreshed automatically after upgrades.
digest = hashlib.sha256()
for f in payload_files:
    digest.update(str(f.relative_to(ROOT)).encode())
    digest.update(f.read_bytes())
build_dir = Path(workpath)
build_dir.mkdir(parents=True, exist_ok=True)
(build_dir / ".build_id").write_text(digest.hexdigest()[:16])
datas.append((str(build_dir / ".build_id"), "payload"))
datas.append((str(SPEC_DIR / "assets" / "icon.png"), "desktop_assets"))

# ---------------------------------------------------------------------------
# 2. Hidden imports: the app/src modules are loaded at runtime from the
#    workspace, so PyInstaller cannot see their imports. Scan them here and
#    bundle every third-party/stdlib module they reference.
# ---------------------------------------------------------------------------
local = {p.stem for d in ("app", "src/practicum") for p in (ROOT / d).glob("*.py")} | {"practicum"}


def module_exists(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


hidden = set()
for d in ("app", "src"):
    for py in (ROOT / d).rglob("*.py"):
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names if a.name != "*"]
            for n in names:
                if n.split(".")[0] in local or n.startswith("__future__"):
                    continue
                if module_exists(n):
                    hidden.add(n)

binaries = []
for pkg in ("streamlit", "altair", "pydeck"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hidden.update(h)
for dist in ("streamlit", "pandas", "numpy", "scipy", "scikit-learn", "openpyxl", "altair", "pyarrow", "matplotlib", "uvicorn", "starlette"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass
hidden.update({"uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
               "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on"})
hidden = sorted(h for h in hidden if module_exists(h.split(".")[0]))

a = Analysis(
    [str(SPEC_DIR / "sogility_desktop.py")],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "IPython", "jupyter", "notebook", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

icon = str(SPEC_DIR / "assets" / ("icon.icns" if sys.platform == "darwin" else "icon.ico"))

if sys.platform == "win32":
    v = tuple(int(x) for x in APP_VERSION.split(".")) + (0,)
    (build_dir / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Sogility'),
      StringStruct('FileDescription', '{APP_NAME}'),
      StringStruct('FileVersion', '{APP_VERSION}'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{APP_VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon,
    version=str(build_dir / "version_info.txt") if sys.platform == "win32" else None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_NAME)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=icon,
        bundle_identifier=BUNDLE_ID,
        version=APP_VERSION,
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSRequiresAquaSystemAppearance": False,
        },
    )
