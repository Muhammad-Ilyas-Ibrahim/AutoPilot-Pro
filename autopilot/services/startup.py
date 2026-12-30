"""Register / unregister AutoPilot Pro to start with Windows (current user)."""
from __future__ import annotations

import sys

from .. import APP_ID, paths

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_registered() -> bool:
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
