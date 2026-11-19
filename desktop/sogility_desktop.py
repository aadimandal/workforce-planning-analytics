"""Sogility Staffing Planner - native desktop shell (macOS / Windows).

Wraps the existing Streamlit application (app/sogility_stage2_v2.py) in a
native Qt window. None of the existing application code is modified.

How it works
------------
* The same executable runs in two modes:
    - GUI mode (default): opens the Qt window, starts a private Streamlit
      server as a child process on a free 127.0.0.1 port and displays it in an
      embedded Chromium view (QtWebEngine).
    - Server mode (``--serve``): runs the Streamlit server for the GUI.
* Packaged builds copy the application files (app/, src/, samples/, ...) into
  a per-user *workspace* on first launch and after every upgrade. The original
  code resolves ``ROOT`` from ``__file__`` and writes plans/configs into
  ``ROOT/outputs`` and ``ROOT/data``; running from a writable workspace keeps
  that behaviour intact (installed app folders are read-only). The
  ``outputs/`` and ``data/`` folders are never overwritten on upgrade.
* In development (``python desktop/sogility_desktop.py``) the app runs directly
  from the project folder, exactly like ``scripts/run_app.sh``.

Build packaged apps with desktop/build_macos.sh or desktop/build_windows.ps1.
"""
from __future__ import annotations

import argparse
import hashlib
import multiprocessing
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = "Sogility Staffing Planner"
APP_ORG = "Sogility"
MAIN_SCRIPT = Path("app") / "sogility_stage2_v2.py"

# Application content copied into the per-user workspace. User data folders
# (outputs/, data/) are deliberately absent so upgrades never touch them.
# Keep in sync with PAYLOAD_ITEMS in sogility_desktop.spec.
PAYLOAD_ITEMS = ("app", "src", "samples", ".streamlit", "VERSION")
USER_DATA_ITEMS = ("outputs", "data")
FROZEN = bool(getattr(sys, "frozen", False))


# --------------------------------------------------------------------------
# Paths and workspace
# --------------------------------------------------------------------------
def project_root() -> Path:
    """Source of the application files (bundle payload or the dev checkout)."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "payload"
    return Path(__file__).resolve().parents[1]


def _read_version() -> str:
    try:
        return (project_root() / "VERSION").read_text().strip()
    except OSError:
        return "0.0.0"


APP_VERSION = _read_version()


def user_data_dir() -> Path:
    override = os.environ.get("SOGILITY_DESKTOP_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


def payload_fingerprint(root: Path) -> str:
    stamp = root / ".build_id"
    if stamp.is_file():
        return stamp.read_text().strip()
    digest = hashlib.sha256()
    for name in PAYLOAD_ITEMS:
        base = root / name
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else []
        for path in files:
            if "__pycache__" in path.parts:
                continue
            digest.update(str(path.relative_to(root)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def prepare_workspace(log=print) -> Path:
    """Return the folder the Streamlit app should run from."""
    source = project_root()
    if not FROZEN and not os.environ.get("SOGILITY_DESKTOP_FORCE_WORKSPACE"):
        return source

    workspace = user_data_dir() / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    for name in USER_DATA_ITEMS:
        (workspace / name).mkdir(exist_ok=True)

    wanted = payload_fingerprint(source)
    marker = workspace / ".installed_build"
    if marker.is_file() and marker.read_text().strip() == wanted and (workspace / MAIN_SCRIPT).is_file():
        return workspace

    log(f"Installing application files {wanted} into {workspace}")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
    for name in PAYLOAD_ITEMS:
        src, dst = source / name, workspace / name
        if not src.exists():
            continue
        staged = workspace / f".staging_{name.strip('.')}"
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        if src.is_dir():
            shutil.copytree(src, staged, ignore=ignore)
        else:
            shutil.copy2(src, staged)
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        staged.rename(dst)
    marker.write_text(wanted)
    return workspace


# --------------------------------------------------------------------------
# Server mode (child process)
# --------------------------------------------------------------------------
def _watch_parent(parent_pid: int) -> None:
    """Exit the server if the desktop window process disappears (e.g. crash)."""

    def alive() -> bool:
        if os.name == "nt":
            import ctypes

            SYNCHRONIZE, WAIT_TIMEOUT = 0x00100000, 0x102
            handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, parent_pid)
            if not handle:
                return False
            try:
                return ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        return os.getppid() == parent_pid

    while True:
        time.sleep(2)
        if not alive():
            os._exit(0)


def run_server(root: Path, port: int, parent_pid: int | None) -> None:
    root = root.resolve()
    # Windowed (no-console) builds start with sys.stdout/stderr set to None,
    # which breaks Streamlit/click logging. Route them to the engine log.
    log_file = os.environ.get("SOGILITY_SERVER_LOG")
    if sys.stdout is None or sys.stderr is None:
        stream = open(log_file or os.devnull, "a", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    os.chdir(root)  # .streamlit/config.toml (theme) and Path.cwd() users
    sys.dont_write_bytecode = True
    for entry in (root / "app", root / "src"):
        if str(entry) not in sys.path:
            sys.path.insert(0, str(entry))
    os.environ["PYTHONPATH"] = os.pathsep.join([str(root / "src"), str(root / "app")])
    os.environ.setdefault("MPLBACKEND", "Agg")
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")

    if parent_pid:
        threading.Thread(target=_watch_parent, args=(parent_pid,), daemon=True).start()

    from streamlit.web import bootstrap

    flags = {
        "server.address": "127.0.0.1",
        "server.port": port,
        "server.headless": True,
        "server.fileWatcherType": "none",
        "server.runOnSave": False,
        "browser.gatherUsageStats": False,
        "browser.serverAddress": "127.0.0.1",
        "browser.serverPort": port,
        # Frozen builds are not under site-packages, which makes Streamlit
        # think it is a dev checkout and look for a Node dev server.
        "global.developmentMode": False,
    }
    bootstrap.load_config_options(flag_options=flags)
    bootstrap.run(str(root / MAIN_SCRIPT), False, [], flags)


# --------------------------------------------------------------------------
# GUI mode
# --------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def server_command(root: Path, port: int) -> list[str]:
    args = ["--serve", "--root", str(root), "--port", str(port), "--parent-pid", str(os.getpid())]
    if FROZEN:
        return [sys.executable, *args]
    return [sys.executable, "-B", str(Path(__file__).resolve()), *args]


LOADING_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;background:#fff;color:#000}
.box{text-align:center}.t{font-size:22px;font-weight:600;margin-bottom:10px}
.s{color:#687787;font-size:14px}.bar{width:220px;height:4px;background:#F6F7F5;border-radius:2px;
margin:22px auto 0;overflow:hidden}.bar i{display:block;width:40%;height:100%;background:#30BE20;
animation:m 1.2s ease-in-out infinite}@keyframes m{0%{margin-left:-40%}100%{margin-left:100%}}
pre{text-align:left;max-width:860px;max-height:55vh;overflow:auto;background:#F6F7F5;padding:12px;
font-size:12px;white-space:pre-wrap}</style></head><body><div class="box">%BODY%</div></body></html>"""


def gui_main() -> int:
    from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl, Signal
    from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence
    from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMessageBox

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationVersion(APP_VERSION)
    icon_path = Path(__file__).resolve().parent / "assets" / "icon.png"
    if FROZEN:
        icon_path = Path(sys._MEIPASS) / "desktop_assets" / "icon.png"  # type: ignore[attr-defined]
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    home = user_data_dir()
    logs = home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "server.log"

    def page_html(body: str) -> str:
        return LOADING_HTML.replace("%BODY%", body)

    class ExternalLinkPage(QWebEnginePage):
        """Keeps navigation inside the local app; everything else opens in the browser."""

        def __init__(self, profile, base_url_getter, parent=None):
            super().__init__(profile, parent)
            self._base = base_url_getter

        def _is_local(self, url: QUrl) -> bool:
            base = self._base()
            return url.scheme() in ("data", "about", "blob") or (
                base is not None and url.host() == base.host() and url.port() == base.port()
            )

        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if is_main_frame and not self._is_local(url) and url.scheme() in ("http", "https", "mailto"):
                QDesktopServices.openUrl(url)
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        def createWindow(self, _type):
            # target=_blank links: route the first navigation to the system browser.
            popup = QWebEnginePage(self.profile(), self)

            def forward(url):
                if url.isValid() and url.scheme() in ("http", "https", "mailto"):
                    QDesktopServices.openUrl(url)
                popup.deleteLater()

            popup.urlChanged.connect(forward)
            return popup

    class Bridge(QObject):
        ready = Signal()
        failed = Signal(str)

    class MainWindow(QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle(APP_NAME)
            self.settings = QSettings()
            self.process: subprocess.Popen | None = None
            self.base_url: QUrl | None = None
            self.log_handle = None
            self.bridge = Bridge()
            self.bridge.ready.connect(self._on_ready)
            self.bridge.failed.connect(self._on_failed)

            self.profile = QWebEngineProfile("sogility", self)
            self.profile.setPersistentStoragePath(str(home / "webengine"))
            self.profile.setCachePath(str(home / "webengine-cache"))
            self.profile.downloadRequested.connect(self._on_download)

            self.view = QWebEngineView(self)
            self.view.setPage(ExternalLinkPage(self.profile, lambda: self.base_url, self.view))
            self.setCentralWidget(self.view)
            self._build_menus()

            geometry = self.settings.value("geometry")
            if geometry is not None:
                self.restoreGeometry(geometry)
            else:
                self.resize(1440, 900)
            self.view.setHtml(page_html('<div class="t">Sogility Staffing Planner</div>'
                                        '<div class="s">Starting the planning engine&hellip;</div>'
                                        '<div class="bar"><i></i></div>'))
            QTimer.singleShot(50, self.start_server)

        # ---- menus -------------------------------------------------------
        def _build_menus(self):
            bar = self.menuBar()
            file_menu = bar.addMenu("&File")
            self._action(file_menu, "Open Saved Plans Folder", self.open_outputs)
            self._action(file_menu, "Open Application Data Folder", lambda: self._reveal(home))
            file_menu.addSeparator()
            self._action(file_menu, "&Quit", self.close, QKeySequence.StandardKey.Quit)

            view_menu = bar.addMenu("&View")
            self._action(view_menu, "&Reload", self.view.reload, QKeySequence.StandardKey.Refresh)
            self._action(view_menu, "Restart Planning Engine", self.restart_server)
            view_menu.addSeparator()
            self._action(view_menu, "Zoom &In", lambda: self._zoom(0.1), QKeySequence.StandardKey.ZoomIn)
            self._action(view_menu, "Zoom &Out", lambda: self._zoom(-0.1), QKeySequence.StandardKey.ZoomOut)
            self._action(view_menu, "Actual Size", lambda: self._zoom(None), "Ctrl+0")

            help_menu = bar.addMenu("&Help")
            self._action(help_menu, "Show Engine Log", lambda: self._reveal(log_path))
            self._action(help_menu, f"About {APP_NAME}", self.about)

        def _action(self, menu, text, slot, shortcut=None):
            action = QAction(text, self)
            if shortcut is not None:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(slot)
            menu.addAction(action)
            return action

        def _zoom(self, delta):
            factor = 1.0 if delta is None else min(3.0, max(0.3, self.view.zoomFactor() + delta))
            self.view.setZoomFactor(factor)

        def _reveal(self, path: Path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

        def open_outputs(self):
            root = self.workspace if hasattr(self, "workspace") else home
            target = root / "outputs"
            target.mkdir(parents=True, exist_ok=True)
            self._reveal(target)

        def about(self):
            QMessageBox.about(self, APP_NAME, f"<b>{APP_NAME}</b><br>Version {APP_VERSION}<br><br>"
                              f"Application data:<br>{home}")

        # ---- server lifecycle -------------------------------------------
        def start_server(self):
            try:
                self.workspace = prepare_workspace(log=lambda m: None)
            except Exception as exc:  # noqa: BLE001
                self._on_failed(f"Could not prepare the application workspace:\n{exc}")
                return
            port = free_port()
            self.base_url = QUrl(f"http://127.0.0.1:{port}/")
            self.log_handle = open(log_path, "w", encoding="utf-8", errors="replace")
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1",
                       SOGILITY_SERVER_LOG=str(log_path))
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            self.process = subprocess.Popen(
                server_command(self.workspace, port), cwd=str(self.workspace), env=env,
                stdin=subprocess.DEVNULL, stdout=self.log_handle, stderr=subprocess.STDOUT, **kwargs,
            )
            threading.Thread(target=self._wait_ready, args=(self.process, port), daemon=True).start()

        def _wait_ready(self, process, port):
            health = f"http://127.0.0.1:{port}/_stcore/health"
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self.bridge.failed.emit(f"The planning engine stopped (exit code {process.returncode}).")
                    return
                try:
                    with urllib.request.urlopen(health, timeout=1) as resp:
                        if resp.status == 200:
                            self.bridge.ready.emit()
                            return
                except OSError:
                    pass
                time.sleep(0.25)
            self.bridge.failed.emit("The planning engine did not start within 3 minutes.")

        def _on_ready(self):
            self.view.setUrl(self.base_url)

        def _on_failed(self, message):
            from html import escape

            try:
                tail = log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
            except OSError:
                tail = ""
            self.view.setHtml(page_html(
                f'<div class="t">Unable to start</div><div class="s">{escape(message)}</div>'
                f'<div class="s">Use View &rarr; Restart Planning Engine to try again. Log: {escape(str(log_path))}</div>'
                f'<pre>{escape(tail)}</pre>'))

        def stop_server(self):
            proc, self.process = self.process, None
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            if self.log_handle is not None:
                self.log_handle.close()
                self.log_handle = None

        def restart_server(self):
            self.stop_server()
            self.view.setHtml(page_html('<div class="t">Restarting&hellip;</div><div class="bar"><i></i></div>'))
            QTimer.singleShot(50, self.start_server)

        # ---- downloads (st.download_button) ------------------------------
        def _on_download(self, download: QWebEngineDownloadRequest):
            last_dir = self.settings.value("download_dir") or str(Path.home() / "Downloads")
            suggested = str(Path(last_dir) / download.downloadFileName())
            target, _ = QFileDialog.getSaveFileName(self, "Save file", suggested)
            if not target:
                download.cancel()
                return
            target_path = Path(target)
            self.settings.setValue("download_dir", str(target_path.parent))
            download.setDownloadDirectory(str(target_path.parent))
            download.setDownloadFileName(target_path.name)

            def finished():
                if download.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                    self.statusBar().showMessage(f"Saved {target_path}", 8000)
                elif download.state() == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
                    QMessageBox.warning(self, "Download failed", download.interruptReasonString())

            download.isFinishedChanged.connect(finished)
            download.accept()

        def closeEvent(self, event):
            self.settings.setValue("geometry", self.saveGeometry())
            self.stop_server()
            super().closeEvent(event)

    window = MainWindow()
    window.show()
    app.aboutToQuit.connect(window.stop_server)
    return app.exec()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=8502, help=argparse.SUPPRESS)
    parser.add_argument("--parent-pid", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--prepare-workspace", action="store_true",
                        help="Install/refresh application files into the user workspace and exit.")
    # macOS may pass -psn_* on first launch from Finder; ignore unknown args.
    args, _unknown = parser.parse_known_args(argv)

    if args.serve:
        run_server(args.root or prepare_workspace(), args.port, args.parent_pid)
        return 0
    if args.prepare_workspace:
        print(prepare_workspace())
        return 0
    return gui_main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
