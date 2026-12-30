"""Mouse and keyboard control with a selectable backend.

``pyautogui``     - general purpose, virtual-key events.
``pydirectinput`` - DirectInput scan codes; works in games / apps that ignore
                    virtual keys.
``clipboard``     - (typing only) paste the text; fastest and unicode-safe.
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Iterable, List, Optional

ENGINES = [("pyautogui", "PyAutoGUI"), ("pydirectinput", "PyDirectInput")]
TYPE_ENGINES = ENGINES + [("clipboard", "Clipboard paste (unicode safe)")]

_failsafe = True


def configure(failsafe: bool = True) -> None:
    global _failsafe
    _failsafe = bool(failsafe)


def _pag():
    import pyautogui
    pyautogui.FAILSAFE = _failsafe
    pyautogui.PAUSE = 0.02
    return pyautogui


def _pdi():
    import pydirectinput
    pydirectinput.FAILSAFE = _failsafe
    pydirectinput.PAUSE = 0.02
    return pydirectinput


def backend(engine: str):
    return _pdi() if engine == "pydirectinput" else _pag()


# ------------------------------------------------------------------ mouse

def position():
    return tuple(_pag().position())


def move(x: int, y: int, duration: float = 0.25, engine: str = "pyautogui") -> None:
    if engine == "pydirectinput":
        _pdi().moveTo(int(x), int(y))
    else:
        p = _pag()
        p.moveTo(int(x), int(y), duration=max(0.0, float(duration)), tween=p.easeOutQuad)


def click(x: Optional[int] = None, y: Optional[int] = None, button: str = "left", clicks: int = 1,
          engine: str = "pyautogui", move_duration: float = 0.25, interval: float = 0.08) -> None:
    if x is not None and y is not None:
        move(x, y, move_duration, engine)
        time.sleep(0.05)
    b = backend(engine)
    b.click(clicks=max(1, int(clicks)), interval=interval, button=button)


def mouse_down(button="left", engine="pyautogui"):
    backend(engine).mouseDown(button=button)


def mouse_up(button="left", engine="pyautogui"):
    backend(engine).mouseUp(button=button)


def drag(x1, y1, x2, y2, duration=0.5, button="left", engine="pyautogui"):
    move(x1, y1, 0.15, engine)
    mouse_down(button, engine)
    time.sleep(0.05)
    move(x2, y2, duration, engine)
    time.sleep(0.05)
    mouse_up(button, engine)


def scroll(amount: int, x: Optional[int] = None, y: Optional[int] = None) -> None:
    p = _pag()
    if x is not None and y is not None:
        p.scroll(int(amount), x=int(x), y=int(y))
    else:
        p.scroll(int(amount))


# --------------------------------------------------------------- keyboard

_SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8",
    "(": "9", ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";",
    '"': "'", "<": ",", ">": ".", "?": "/", "~": "`",
}


def _pdi_type(text: str, interval: float) -> None:
    """pydirectinput only maps unshifted keys - add shift handling ourselves."""
    d = _pdi()
    for ch in text:
        if ch == "\n":
            d.press("enter")
        elif ch == "\t":
            d.press("tab")
        elif ch.isupper() and ch.lower() in d.KEYBOARD_MAPPING:
            d.keyDown("shift"); d.press(ch.lower()); d.keyUp("shift")
        elif ch in _SHIFTED:
            d.keyDown("shift"); d.press(_SHIFTED[ch]); d.keyUp("shift")
        elif ch in d.KEYBOARD_MAPPING:
            d.press(ch)
        else:
            # Not representable by scan codes - fall back to a unicode paste.
            set_clipboard_text(ch)
            hotkey(["ctrl", "v"], "pydirectinput")
        if interval:
            time.sleep(interval)


def type_text(text: str, engine: str = "pyautogui", interval: float = 0.03, check=None) -> None:
    if not text:
        return
    if engine == "clipboard":
        set_clipboard_text(text)
        time.sleep(0.05)
        hotkey(["ctrl", "v"], "pyautogui")
        return
    # Type in chunks so long texts stay interruptible.
    for i in range(0, len(text), 20):
        if check:
            check()
        chunk = text[i:i + 20]
        if engine == "pydirectinput":
            _pdi_type(chunk, interval)
        else:
            _pag().write(chunk, interval=interval)


def parse_keys(combo: str) -> List[str]:
    aliases = {"control": "ctrl", "cmd": "win", "windows": "win", "return": "enter",
               "escape": "esc", "del": "delete", "plus": "+", "spacebar": "space"}
    keys = []
    for part in combo.replace(" ", "").split("+"):
        if not part:
            continue
        k = part.lower()
        keys.append(aliases.get(k, k))
    return keys


def hotkey(keys: Iterable[str], engine: str = "pyautogui") -> None:
    keys = list(keys)
    if not keys:
        return
    if engine == "pydirectinput":
        d = _pdi()
        for k in keys:
            d.keyDown(k)
            time.sleep(0.02)
        for k in reversed(keys):
            d.keyUp(k)
            time.sleep(0.02)
    else:
        _pag().hotkey(*keys, interval=0.03)


def press(key: str, presses: int = 1, interval: float = 0.05, engine: str = "pyautogui") -> None:
    backend(engine).press(key, presses=max(1, int(presses)), interval=interval)


# -------------------------------------------------------------- clipboard

def set_clipboard_text(text: str) -> None:
    """Set the Windows clipboard from any thread (Qt's clipboard is GUI-thread only)."""
    if sys.platform != "win32":
        import pyperclip  # type: ignore
        pyperclip.copy(text)
        return
    CF_UNICODETEXT, GMEM_MOVEABLE = 13, 0x0002
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    k32.GlobalAlloc.restype = ctypes.c_void_p
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    data = (text or "").encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("Clipboard is busy")
    try:
        u32.EmptyClipboard()
        h = k32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        ptr = k32.GlobalLock(h)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(h)
        u32.SetClipboardData(CF_UNICODETEXT, h)
    finally:
        u32.CloseClipboard()
