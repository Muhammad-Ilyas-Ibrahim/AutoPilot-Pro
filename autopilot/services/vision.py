"""Screen capture, template matching and screen-change detection.

Uses Pillow for capture (all monitors) and OpenCV ``matchTemplate`` for fast,
confidence-scored matching. All coordinates are absolute *physical* pixels in
the Windows virtual desktop, the same space pyautogui uses for the mouse.

On macOS the mouse works in *points* while screenshots come back in Retina
pixels (2x), so captures are scaled to points: found positions can be clicked
directly. macOS capture covers the main display.
"""
from __future__ import annotations

import ctypes
import datetime as _dt
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageGrab

from .. import paths

Region = Tuple[int, int, int, int]   # x, y, w, h


def ensure_dpi_awareness() -> None:
    """Make the process per-monitor DPI aware so pixels are physical pixels."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _mac_screen_size() -> Tuple[int, int]:
    """Main display size in points (pyautogui's coordinate space on macOS)."""
    import pyautogui
    w, h = pyautogui.size()
    return int(w), int(h)


def _to_points(img: Image.Image, size: Tuple[int, int]) -> Image.Image:
    if img.size == tuple(size) or size[0] <= 0 or size[1] <= 0:
        return img
    return img.resize(size, Image.LANCZOS)


def virtual_screen() -> Region:
    if sys.platform == "win32":
        u = ctypes.windll.user32
        return (u.GetSystemMetrics(76), u.GetSystemMetrics(77),
                u.GetSystemMetrics(78), u.GetSystemMetrics(79))
    if sys.platform == "darwin":
        w, h = _mac_screen_size()
        return (0, 0, w, h)
    img = ImageGrab.grab()
    return (0, 0, img.width, img.height)


def monitor_rects() -> dict:
    """Physical rect of each monitor, keyed by device name (e.g. '\\\\.\\DISPLAY1')."""
    out: dict = {}
    if sys.platform != "win32":
        return out
    try:
        from ctypes import wintypes

        class MONITORINFOEXW(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                        ("szDevice", wintypes.WCHAR * 32)]

        proc_t = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                                    ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        def cb(hmon, _hdc, _rect, _lp):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcMonitor
                out[info.szDevice] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
            return 1

        ctypes.windll.user32.EnumDisplayMonitors(None, None, proc_t(cb), 0)
    except Exception:
        return {}
    return out


def grab(region: Optional[Region] = None) -> Tuple[Image.Image, Tuple[int, int]]:
    """Capture the screen (or a region). Returns (RGB image, (origin_x, origin_y))."""
    if region and region[2] > 0 and region[3] > 0:
        x, y, w, h = [int(v) for v in region]
        if sys.platform == "darwin":
            img = _to_points(ImageGrab.grab(bbox=(x, y, x + w, y + h)), (w, h))
            return img.convert("RGB"), (x, y)
        img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
        return img.convert("RGB"), (x, y)
    if sys.platform == "darwin":
        img = _to_points(ImageGrab.grab(), _mac_screen_size())
        return img.convert("RGB"), (0, 0)
    img = ImageGrab.grab(all_screens=True)
    vx, vy, _, _ = virtual_screen()
    return img.convert("RGB"), (vx, vy)


def _to_cv(img: Image.Image, gray: bool) -> np.ndarray:
    import cv2
    arr = np.asarray(img.convert("RGB"))
    return cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY if gray else cv2.COLOR_RGB2BGR)


_TEMPLATE_CACHE = {}


def load_template(path: str, gray: bool) -> np.ndarray:
    import cv2
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Reference image not found: {path}")
    key = (str(p), p.stat().st_mtime, gray)
    if key in _TEMPLATE_CACHE:
        return _TEMPLATE_CACHE[key]
    data = np.fromfile(str(p), dtype=np.uint8)          # unicode-safe
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"Could not read image: {path}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    if gray:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    if len(_TEMPLATE_CACHE) > 64:
        _TEMPLATE_CACHE.clear()
    _TEMPLATE_CACHE[key] = img
    return img


@dataclass
class Match:
    x: int
    y: int
    w: int
    h: int
    score: float

    @property
    def center(self) -> Tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2


def best_match(template_path: str, region: Optional[Region] = None, grayscale: bool = True,
               multiscale: bool = False, screen: Optional[Tuple[Image.Image, Tuple[int, int]]] = None
               ) -> Optional[Match]:
    """Best match of the template on screen, whatever its score (None if impossible)."""
    import cv2
    img, (ox, oy) = screen or grab(region)
    hay = _to_cv(img, grayscale)
    tpl0 = load_template(template_path, grayscale)
    scales: Sequence[float] = (1.0, 0.9, 1.1, 0.8, 1.25, 0.75, 1.5, 0.67) if multiscale else (1.0,)
    best: Optional[Match] = None
    for s in scales:
        tpl = tpl0 if s == 1.0 else cv2.resize(tpl0, None, fx=s, fy=s,
                                               interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        th, tw = tpl.shape[:2]
        if th < 4 or tw < 4 or th > hay.shape[0] or tw > hay.shape[1]:
            continue
        res = cv2.matchTemplate(hay, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if not np.isfinite(max_val):
            continue
        if best is None or max_val > best.score:
            best = Match(max_loc[0] + ox, max_loc[1] + oy, tw, th, float(max_val))
    return best


def locate(template_path: str, confidence: float = 0.8, region: Optional[Region] = None,
           grayscale: bool = True, multiscale: bool = False) -> Optional[Match]:
    m = best_match(template_path, region, grayscale, multiscale)
    return m if (m and m.score >= confidence) else None


def image_visible(template_path: str, confidence: float = 0.8, region: Optional[Region] = None) -> bool:
    return locate(template_path, confidence, region) is not None


# -------------------------------------------------------- change detection

def difference_percent(a: Image.Image, b: Image.Image, pixel_threshold: int = 28) -> float:
    """Percentage of pixels that differ noticeably between two captures."""
    if a.size != b.size:
        b = b.resize(a.size)
    ga = np.asarray(a.convert("L"), dtype=np.int16)
    gb = np.asarray(b.convert("L"), dtype=np.int16)
    changed = np.abs(ga - gb) > pixel_threshold
    return float(changed.mean() * 100.0)


def load_image(path: str) -> Image.Image:
    with Image.open(path) as im:
        return im.convert("RGB")


# ------------------------------------------------------------ screenshots

def save_screenshot(prefix: str = "capture", region: Optional[Region] = None,
                    folder: Optional[str] = None) -> str:
    img, _ = grab(region)
    out_dir = Path(folder) if folder else paths.CAPTURES_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in prefix)[:40] or "capture"
    path = out_dir / f"{safe}_{stamp}.png"
    img.save(path)
    if not folder:
        _prune(out_dir, keep=300)
    return str(path)


def save_image(img: Image.Image, prefix: str = "capture") -> str:
    paths.CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    path = paths.CAPTURES_DIR / f"{prefix}_{stamp}.png"
    img.save(path)
    return str(path)


def _prune(folder: Path, keep: int) -> None:
    try:
        files = sorted(folder.glob("*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
        for f in files[keep:]:
            f.unlink(missing_ok=True)
    except Exception:
        pass
