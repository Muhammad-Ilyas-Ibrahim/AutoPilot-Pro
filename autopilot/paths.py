"""Filesystem locations used by the application.

All user data lives under %APPDATA%\\AutoPilotPro on Windows and
~/Library/Application Support/AutoPilotPro on macOS, so the app finds the same
workflows whether it is started manually or by the system at login.
Set AUTOPILOT_DATA_DIR to override (handy for portable installs / tests).
"""
import os
import sys
from pathlib import Path

from . import APP_ID


def _base_dir() -> Path:
    override = os.environ.get("AUTOPILOT_DATA_DIR")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    return Path.home() / f".{APP_ID.lower()}"


DATA_DIR = _base_dir()
WORKFLOWS_DIR = DATA_DIR / "workflows"
ASSETS_DIR = DATA_DIR / "assets"
HISTORY_DIR = DATA_DIR / "history"
CAPTURES_DIR = DATA_DIR / "captures"
SETTINGS_FILE = DATA_DIR / "settings.json"
SCHEDULES_FILE = DATA_DIR / "schedules.json"
LOG_FILE = DATA_DIR / "autopilot.log"

FROZEN = bool(getattr(sys, "frozen", False))
# In a PyInstaller build bundled data files live in sys._MEIPASS (the "_internal" folder).
APP_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
SAMPLES_DIR = APP_ROOT / "samples"


def ensure_dirs() -> None:
    for d in (DATA_DIR, WORKFLOWS_DIR, ASSETS_DIR, HISTORY_DIR, CAPTURES_DIR):
        d.mkdir(parents=True, exist_ok=True)


def mac_app_bundle():
    """The enclosing ``AutoPilot Pro.app`` when running the packaged macOS app, else None."""
    if not FROZEN or sys.platform != "darwin":
        return None
    exe = Path(sys.executable).resolve()          # …/AutoPilot Pro.app/Contents/MacOS/AutoPilotPro
    app = exe.parent.parent.parent
    return app if app.suffix == ".app" else None


def launcher_argv(extra_args=()) -> list:
    """argv that starts this application (used for the macOS login item)."""
    app = mac_app_bundle()
    if app is not None:
        # Through LaunchServices so macOS treats it as a normal app launch.
        return ["/usr/bin/open", "-a", str(app), "--args"] + list(extra_args)
    if FROZEN:
        return [sys.executable] + list(extra_args)
    return [sys.executable, str(APP_ROOT / "main.py")] + list(extra_args)


def launcher_command(extra_args=()) -> str:
    """Command line that starts this application (used for Windows startup)."""
    if FROZEN:
        return " ".join([f'"{sys.executable}"'] + list(extra_args))
    exe = Path(sys.executable)
    # Prefer pythonw.exe so no console window flashes at login.
    if exe.name.lower() == "python.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.exists():
            exe = candidate
    main = APP_ROOT / "main.py"
    parts = [f'"{exe}"', f'"{main}"'] + list(extra_args)
    return " ".join(parts)
