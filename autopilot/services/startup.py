"""Register / unregister AutoPilot Pro to start at login (current user).

Windows: a value under HKCU\\...\\CurrentVersion\\Run.
macOS:   a LaunchAgent in ~/Library/LaunchAgents (read by launchd at next login).
"""
from __future__ import annotations

import plistlib
import sys
from pathlib import Path

from .. import APP_ID, paths

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MAC_LABEL = f"com.{APP_ID.lower()}.startup"


def mac_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"


def is_registered() -> bool:
    if sys.platform == "darwin":
        return mac_agent_path().exists()
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_ID)
            return True
    except OSError:
        return False


def set_registered(enabled: bool) -> None:
    if sys.platform == "darwin":
        _set_mac(enabled)
        return
    if sys.platform != "win32":
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, paths.launcher_command(["--startup"]))
        else:
            try:
                winreg.DeleteValue(k, APP_ID)
            except OSError:
                pass


def _set_mac(enabled: bool) -> None:
    path = mac_agent_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    plist = {
        "Label": MAC_LABEL,
        "ProgramArguments": paths.launcher_argv(["--startup"]),
        "RunAtLoad": True,
        "ProcessType": "Interactive",
    }
    path.write_bytes(plistlib.dumps(plist))
