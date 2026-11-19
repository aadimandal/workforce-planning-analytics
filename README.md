# Sogility Staffing Planner

A workforce-planning application for Sogility training facilities. It forecasts
athlete demand and recommends **how many trainers are needed in every 30-minute
interval for the next four weeks**, then lets managers review the plan, compare
cost/coverage trade-offs, update it weekly and export it to Excel.

The app is built with [Streamlit](https://streamlit.io). It can be used in two ways:

| | How | Best for |
| --- | --- | --- |
| **Web app** | Run from source, opens in your browser | Development, quick testing |
| **Desktop app** | Native macOS `.app`/`.dmg` and Windows `.exe`/installer | Managers and client teams. No Python needed |

Both use exactly the same application code in `app/` and `src/`.

---

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Running the web app](#running-the-web-app)
- [Building the desktop app](#building-the-desktop-app)
- [Automated builds on GitHub](#automated-builds-on-github)
- [Sharing the desktop app](#sharing-the-desktop-app)
- [Where data is stored](#where-data-is-stored)
- [Releasing a new version](#releasing-a-new-version)
- [Input data](#input-data)
- [Project structure](#project-structure)
- [How the desktop app works](#how-the-desktop-app-works)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Scope and limitations](#scope-and-limitations)

---

## Features

The app has six sections, reached from the sidebar:

- **Overview**: the active plan at a glance: dates, staffing preference, coverage and cost summary.
- **Staffing Planner**: create a new four-week plan, update an existing plan with refreshed data, or **Try demo** with bundled synthetic data.
  - Upload one provider operating-history CSV or ZIP; it is validated before use.
  - Confirm membership, operating hours, trainer limits, wage and the plan start date.
  - Choose a staffing strategy: Q80 (control labour cost), Q90 (balanced) or Q95 (prioritise availability).
  - Weekly updates keep the next two weeks protected and only re-plan editable weeks.
- **Staffing Schedule**: half-hour trainer headcount calendar for the four weeks.
- **Demand & Capacity**: forecast demand against planned capacity.
- **Business Insights**: modelled labour cost, coverage and membership break-even views.
- **Help & Documentation**: in-app guide for managers.

Plans, revisions and facility settings are saved locally and can be downloaded as Excel workbooks.

---

## Quick start

**Requirements:** Python **3.12** (64-bit) and Git.
- macOS: `brew install python@3.12` or the installer from [python.org](https://www.python.org/downloads/).
- Windows: the installer from [python.org](https://www.python.org/downloads/). Tick *Add Python to PATH*; the `py` launcher is installed by default.

```sh
git clone <this-repo-url> sogility-staffing-planner
cd sogility-staffing-planner
```

| Goal | macOS | Windows (PowerShell) |
| --- | --- | --- |
| Run in browser | `bash scripts/run_app.sh` | `powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1` |
| Build desktop app | `bash desktop/build_macos.sh` | `powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1` |

The first run of any script creates a `.venv` virtual environment and installs
the pinned dependencies (a few minutes). Later runs start immediately.

To try the app: open **Staffing Planner → Try demo → Generate demo plan**.

---

## Running the web app

```sh
bash scripts/run_app.sh                          # macOS / Linux
powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1   # Windows
```

Then open <http://127.0.0.1:8502>. Any extra arguments are passed to Streamlit,
for example `bash scripts/run_app.sh --server.port 8600`.

The app binds to `127.0.0.1` (this computer only). Running the web app saves plans
into `outputs/` and `data/` inside the project folder. Both are git-ignored.

<details>
<summary>Manual setup (without the scripts)</summary>

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src:app .venv/bin/python -m streamlit run app/sogility_stage2_v2.py --server.address 127.0.0.1 --server.port 8502
```
On Windows use `.venv\Scripts\python.exe` and `set PYTHONPATH=src;app`.
</details>

---

## Building the desktop app

PyInstaller can't cross-compile, so build the **macOS app on a Mac** and the
**Windows app on Windows**. Or let [GitHub build both](#automated-builds-on-github).

### macOS

```sh
bash desktop/build_macos.sh
```

Output in `dist/desktop/`:

| File | What it is |
| --- | --- |
| `Sogility Staffing Planner.app` | The application |
| `Sogility-Staffing-Planner-<version>-macOS-<arch>.dmg` | Disk image to share (drag-to-Applications) |

The build targets the CPU of the Mac it runs on: `arm64` on Apple Silicon, `x86_64` on Intel.
Takes ~2 minutes after the first dependency install.

**Code signing (recommended for distribution).** Requires an
[Apple Developer Program](https://developer.apple.com/programs/) membership.

```sh
# one-time: store notarization credentials in the keychain
xcrun notarytool store-credentials sogility-notary --apple-id <you@example.com> --team-id <TEAMID>

export CODESIGN_IDENTITY="Developer ID Application: Your Org (TEAMID)"
export NOTARY_PROFILE="sogility-notary"
bash desktop/build_macos.sh
```

Without these variables the app is ad-hoc signed and macOS shows a warning on first open
(see [Sharing](#sharing-the-desktop-app)).

### Windows

On Windows 10/11 x64 with Python 3.12:

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
```

Output in `dist\desktop\`:

| File | What it is |
| --- | --- |
| `Sogility Staffing Planner\` | Portable app folder; run `Sogility Staffing Planner.exe` |
| `Sogility-Staffing-Planner-<version>-Windows-x64.zip` | The portable folder, zipped for sharing |
| `Sogility-Staffing-Planner-<version>-Setup.exe` | Installer with Start-menu/desktop shortcuts. Built only if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed |

The installer installs per-user by default (no admin rights needed).

### Custom icon

The icon in `desktop/assets/icon.png` is a placeholder. Replace it with a 1024×1024 PNG.
The build regenerates `icon.icns` (macOS) and `icon.ico` (Windows) from it automatically.

---

## Automated builds on GitHub

`.github/workflows/build-desktop.yml` runs on every push to `main` or `Handover`, on every
pull request, and on demand (*Actions → Build desktop apps → Run workflow*; GitHub only
offers this button once the workflow file is on the default branch). It:

1. runs the test suite;
2. builds the **macOS DMG** (Apple Silicon and Intel) and the **Windows zip + Setup.exe**;
3. attaches them to the run as downloadable artifacts.

**To publish a release**, push a version tag. The files are attached to a GitHub Release automatically:

```sh
git tag v23.0.0 && git push origin v23.0.0
```

Optional repository secrets `MACOS_CODESIGN_IDENTITY` and `MACOS_NOTARY_PROFILE` enable
signing in CI. That also requires importing the signing certificate into the runner's
keychain, which is not set up in this workflow yet.

---

## Sharing the desktop app

The DMG or the Windows zip/installer is all a recipient needs. Everything is bundled.
They don't need Python or an internet connection.

- **Size:** about 340 MB (macOS DMG). Too large for email; use Google Drive, Dropbox, OneDrive or WeTransfer.
- **macOS CPU:** the DMG only runs on the CPU type it was built for. The file name says which (`arm64` = Apple Silicon M1 or newer, `x86_64` = Intel). Requires macOS 12 or newer.
- **Unsigned macOS builds** are blocked on first open. Recipients should:
  1. drag the app to **Applications** and open it. On the "Not Opened" warning, click **Done**;
  2. go to **System Settings → Privacy & Security** and click **Open Anyway** next to the app;
  3. open it again and confirm.

  If macOS says the app "is damaged", run once in Terminal:
  `xattr -dr com.apple.quarantine "/Applications/Sogility Staffing Planner.app"`
- **Unsigned Windows builds** trigger SmartScreen. Click **More info → Run anyway**.

Signed and notarized macOS builds open with a normal double-click.

---

## Where data is stored

| Mode | Location |
| --- | --- |
| Desktop app, macOS | `~/Library/Application Support/Sogility Staffing Planner/` |
| Desktop app, Windows | `%LOCALAPPDATA%\Sogility Staffing Planner\` |
| Web app from source | `outputs/` and `data/` in the project folder |

Inside the desktop app folder:

```
workspace/          app files plus everything the app saves
  outputs/          saved plans, revisions, facility settings   ← user data
  data/             prepared uploads                            ← user data
  app/ src/ ...     copy of the application code (managed automatically)
logs/server.log     engine log (Help → Show Engine Log)
webengine/          embedded browser storage
```

- All folders are created automatically on first launch; nothing needs to be set up.
- Each user account on a computer has its own data.
- **File → Open Saved Plans Folder** opens `workspace/outputs`.
- Uninstalling or deleting the app **keeps** this folder, so plans are not lost. Delete it manually for a full removal.
- Override the location with the environment variable `SOGILITY_DESKTOP_HOME`.

---

## Releasing a new version

1. Make and test your code changes, then run the tests (see [Testing](#testing)).
2. Bump the version in **`VERSION`**, the only place it is defined.
3. Build: `bash desktop/build_macos.sh` and/or `desktop\build_windows.ps1`, or push a tag and let GitHub build.
4. Share the new DMG/installer.

When users open a new build, the desktop app detects the changed code and refreshes its
copy in `workspace/`. **Saved plans in `outputs/` and `data/` are never touched.**

To try code changes in the desktop window without building:

```sh
.venv/bin/python desktop/sogility_desktop.py      # macOS (after a build has created .venv)
.venv\Scripts\python.exe desktop\sogility_desktop.py   # Windows
```

When run from source, the window uses the project folder directly (like the web app).

**Adding a Python dependency:** add it, pinned, to `requirements.txt`. The desktop build
detects imports in `app/` and `src/` automatically and bundles them.

---

## Input data

- **Demo:** synthetic data for two practice facilities (Westfield and the synthetic
  "Lakeside" test facility), with an initial history and two weekly updates each, is
  bundled in `app/assets/v20/`. *Try demo* uses it.
- **Facilities:** facility IDs, time zones and default operating rules are configured in
  `app/assets/v20/facilities.json`.
- **Live plans** need a facility operating-history export (one CSV or supported ZIP)
  from the data provider. The required format is in
  [`docs/provider-integration/`](docs/provider-integration/README.md); start with
  `Provider_Integration_Specification.md`. A synthetic example is in
  `samples/sogility_operating_history.csv`.
- The app intentionally refuses to build a live plan from synthetic files, or from
  history that is more than two weeks old for the chosen start date.
- **Real facility data must not be committed to this repository.** `data/` and `outputs/` are git-ignored.

---

## Project structure

```
app/                      Streamlit user interface
  sogility_stage2_v2.py   ← entry point
  assets/v20/             bundled demo data and facility configuration
  styles.css              brand styling
src/practicum/            planning engine: validation, forecasting, optimisation, exports
tests/                    unit + Streamlit UI tests (unittest)
desktop/                  desktop app shell and packaging
  sogility_desktop.py     native window (PySide6 / Qt WebEngine) + engine launcher
  sogility_desktop.spec   PyInstaller build definition
  build_macos.sh          macOS build → .app + .dmg
  build_windows.ps1       Windows build → folder + .zip (+ Setup.exe)
  windows_installer.iss   Inno Setup installer script
  macos_entitlements.plist  hardened-runtime entitlements for signing
  make_icons.py           generates .icns / .ico from assets/icon.png
  requirements-desktop.txt  PySide6 + PyInstaller pins
scripts/                  run the web app (run_app.sh / run_app.ps1)
docs/provider-integration/  data-provider file contract and schemas
samples/                  synthetic example operating history
.streamlit/config.toml    Streamlit theme
.github/workflows/        CI: tests + desktop builds + releases
requirements.txt          pinned runtime dependencies
VERSION                   app version (single source of truth)
```

---

## How the desktop app works

```
┌──────────────────────────── Sogility Staffing Planner ───────────────────────────┐
│  Qt window (PySide6)                                                             │
│  ┌──────────────────────────────┐   http://127.0.0.1:<random port>   ┌──────────┐ │
│  │ Embedded Chromium            │ ◄────────────────────────────────► │ Streamlit│ │
│  │ (QtWebEngine) shows the UI   │                                    │ engine   │ │
│  └──────────────────────────────┘                                    │ (child   │ │
│   native menus · Save-file dialogs · file pickers · external links   │ process) │ │
│                                                                      └──────────┘ │
└──────────────────────────────────────────────────────────────────────────────────┘
```

- One executable runs in two modes: the **window** (default) and the **engine** (`--serve`),
  which the window starts as a child process on a free local port. The engine shuts down
  when the window closes or crashes.
- Nothing is exposed to the network; the server listens on `127.0.0.1` only.
- Excel/CSV downloads open a native *Save* dialog. File uploads use the native file picker.
  External links open in the default browser.
- The application code is shipped as plain files and copied into the per-user workspace,
  because the original code saves data next to itself and installed app folders are read-only.
- PySide6 (official Qt for Python, LGPL) is used rather than PyQt5. It supports Apple Silicon
  and Python 3.12 and has a licence suited to distributing a client application.

Menus: **File** (open saved plans / data folder), **View** (reload, restart engine, zoom),
**Help** (engine log, about).

---

## Testing

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:app OMP_NUM_THREADS=2 LOKY_MAX_CPU_COUNT=2 \
  .venv/bin/python -B -m unittest discover -s tests
```

On Windows, set `PYTHONPATH=src;app` and use `.venv\Scripts\python.exe`.
180 tests, about 30 seconds. They include headless Streamlit UI tests and integrity checks
that pin the engine source files: editing a pinned engine file intentionally fails
`test_platform_app`, so update its hash only for reviewed engine changes.

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `python3.12: command not found` | Install Python 3.12, or point the scripts at another 3.12 binary: `PYTHON=/path/to/python3.12 bash desktop/build_macos.sh` |
| Windows: `py -3.12` not found | Install Python 3.12 from python.org, or run `desktop\build_windows.ps1 -Python "C:\Path\To\python.exe"` |
| Port 8502 already in use (web app) | `bash scripts/run_app.sh --server.port 8600` |
| Desktop app shows "Unable to start" | It shows the engine log; also in **Help → Show Engine Log**. Try **View → Restart Planning Engine** |
| Desktop app behaves oddly after an update | Quit, then delete the `workspace/app` and `workspace/src` folders (not `outputs`/`data`) in the data folder; they are recreated on next launch |
| macOS: "app is damaged" / won't open | See [Sharing the desktop app](#sharing-the-desktop-app) |
| Dependencies changed / broken environment | Delete `.venv` and rerun the script |

---

## Scope and limitations

- The primary output is **half-hour trainer headcount**. Managers assign named employees and approve schedules.
- Modelled wages are paid-block assumptions, **not** actual payroll or promised savings.
- There is no live data-provider (Omnify) connector. Inputs are provider file exports, and live-provider acceptance is still pending.
- Facility isolation in the app is not an authentication/authorisation system. The desktop app is a single-user local application with no hosting, accounts or backups.
- Historical evidence panels show only when the corresponding authorised research data is present; otherwise they are disabled.
- Tested on macOS (Apple Silicon, Python 3.12). Windows builds are produced by the scripts and CI but have not yet been verified on a Windows machine. Linux is not supported as a desktop target.
