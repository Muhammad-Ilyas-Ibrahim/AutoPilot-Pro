"""Chromium browser discovery, profile listing and URL launching."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BROWSERS = [
    ("chrome", "Google Chrome"),
    ("edge", "Microsoft Edge"),
    ("brave", "Brave"),
    ("default", "System default browser"),
]

_INFO = {
    "chrome": {
        "exe": "chrome.exe",
        "user_data": r"Google\Chrome\User Data",
        "install": [r"Google\Chrome\Application\chrome.exe"],
    },
    "edge": {
        "exe": "msedge.exe",
        "user_data": r"Microsoft\Edge\User Data",
        "install": [r"Microsoft\Edge\Application\msedge.exe"],
    },
    "brave": {
        "exe": "brave.exe",
        "user_data": r"BraveSoftware\Brave-Browser\User Data",
        "install": [r"BraveSoftware\Brave-Browser\Application\brave.exe"],
    },
}

OPEN_MODES = [
    ("new_tab", "New tab"),
    ("new_window", "New window"),
    ("incognito", "Incognito / private window"),
    ("app", "App window (no address bar)"),
    ("current_tab", "Reuse current tab (address bar)"),
]


def find_executable(browser: str, override: str = "") -> Optional[str]:
    if override and Path(override).exists():
        return override
    info = _INFO.get(browser)
    if not info:
        return None
    if sys.platform == "win32":
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    key = winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{info['exe']}")
                    val, _ = winreg.QueryValueEx(key, None)
                    if val and Path(val).exists():
                        return val
                except OSError:
                    pass
        except ImportError:
            pass
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                     os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            for rel in info["install"]:
                p = Path(base) / rel
                if p.exists():
                    return str(p)
    return None


def user_data_dir(browser: str) -> Optional[Path]:
    info = _INFO.get(browser)
    base = os.environ.get("LOCALAPPDATA")
    if not info or not base:
        return None
    return Path(base) / info["user_data"]


def list_profiles(browser: str = "chrome") -> List[Tuple[str, str]]:
    """[(profile_directory, display_name)] read from the browser's Local State."""
    udd = user_data_dir(browser)
    profiles: List[Tuple[str, str]] = []
    if not udd:
        return profiles
    try:
        state = json.loads((udd / "Local State").read_text(encoding="utf-8"))
        cache: Dict = state.get("profile", {}).get("info_cache", {})
        for directory, meta in cache.items():
            name = meta.get("name") or directory
            email = meta.get("user_name") or ""
            label = f"{name}  ({email})" if email else name
            profiles.append((directory, label))
    except Exception:
        if (udd / "Default").exists():
            profiles.append(("Default", "Default"))
    profiles.sort(key=lambda p: (p[0] != "Default", p[1].lower()))
    return profiles


def open_url(url: str, browser: str = "chrome", profile: str = "", mode: str = "new_tab",
             maximized: bool = False, executable: str = "", extra_args: str = "") -> str:
    """Launch the URL. Returns a short description of what was done."""
    if not url:
        raise ValueError("No URL specified")
    if "://" not in url and not url.startswith(("about:", "chrome:", "edge:", "file:")):
        url = "https://" + url

    if mode == "current_tab":
        from . import input_control as ic
        ic.hotkey(["ctrl", "l"])
        import time
        time.sleep(0.15)
        ic.type_text(url, "clipboard")
        time.sleep(0.1)
        ic.press("enter")
        return "Navigated the current tab"

    if browser == "default":
        webbrowser.open(url, new=1 if mode == "new_window" else 2)
        return "Opened in the default browser"

    exe = find_executable(browser, executable)
    if not exe:
        raise FileNotFoundError(f"{dict(BROWSERS).get(browser, browser)} executable not found. "
                                "Set its path in Settings.")
    args = [exe]
    if profile:
        args.append(f"--profile-directory={profile}")
    if mode == "new_window":
        args.append("--new-window")
    elif mode == "incognito":
        args.append("--incognito" if browser != "edge" else "--inprivate")
    if maximized:
        args.append("--start-maximized")
    if extra_args:
        args.extend(extra_args.split())
    if mode == "app":
        args.append(f"--app={url}")
    else:
        args.append(url)
    flags = 0x00000008 if sys.platform == "win32" else 0   # DETACHED_PROCESS
    subprocess.Popen(args, close_fds=True, creationflags=flags)
    return f"Opened in {dict(BROWSERS).get(browser, browser)}" + (f" ({profile})" if profile else "")
