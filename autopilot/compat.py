"""What the current operating system supports.

AutoPilot Pro is a Windows-first app that also runs on macOS. Features that
have no macOS equivalent (PyDirectInput's DirectInput scan codes, for example)
stay visible on a Mac but are shown disabled with the reason, so workflows
look the same on both systems. On Windows nothing here changes behaviour.
"""
from __future__ import annotations

import sys
from typing import List

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
OS_NAME = "Windows" if IS_WINDOWS else "macOS" if IS_MAC else "Linux"

# The primary shortcut modifier for select-all / copy / paste / address bar.
MOD = "command" if IS_MAC else "ctrl"
MOD_LABEL = "Cmd" if IS_MAC else "Ctrl"

WINDOWS_ONLY = "Windows only"


def windows_only(feature: str) -> str:
    """Reason text shown on a disabled option."""
    return f"{feature} is only available on Windows."


# ------------------------------------------------------------ macOS privacy

def _mac_lib(path: str):
    import ctypes
    return ctypes.cdll.LoadLibrary(path)


def mac_missing_permissions() -> List[str]:
    """Privacy permissions macOS needs for automation that are not granted yet.

    Returns a subset of ["Accessibility", "Screen Recording"]. Empty when
    everything is granted, when it cannot be checked, or when not on macOS.
    """
    if not IS_MAC:
        return []
    missing = []
    try:
        ax = _mac_lib("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        if not ax.AXIsProcessTrusted():
            missing.append("Accessibility")
    except Exception:
        pass
    try:
        cg = _mac_lib("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        if hasattr(cg, "CGPreflightScreenCaptureAccess") and not cg.CGPreflightScreenCaptureAccess():
            missing.append("Screen Recording")
    except Exception:
        pass
    return missing


def mac_request_screen_recording() -> None:
    """Ask macOS to list the app under Screen Recording (shows the system prompt once)."""
    if not IS_MAC:
        return
    try:
        cg = _mac_lib("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        if hasattr(cg, "CGRequestScreenCaptureAccess"):
            cg.CGRequestScreenCaptureAccess()
    except Exception:
        pass


MAC_PRIVACY_PANES = {
    "Accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
    "Screen Recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
}
