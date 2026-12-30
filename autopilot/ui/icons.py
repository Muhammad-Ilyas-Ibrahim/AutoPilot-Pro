"""Vector icon set (24x24 stroke icons), rendered and tinted at runtime.

Icons are defined as SVG fragments so they stay crisp at any DPI and take any
theme colour. ``{c}`` inside a fragment is replaced by the requested colour.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer


def _gear() -> str:
    cx = cy = 12
    teeth, r_out, r_in = 8, 10, 7.6
    pts = []
    for i in range(teeth * 2):
        ang0 = (i / (teeth * 2)) * 2 * math.pi
        ang1 = ((i + 1) / (teeth * 2)) * 2 * math.pi
        r = r_out if i % 2 == 0 else r_in
        for a in (ang0 + 0.07, ang1 - 0.07):
            pts.append(f"{cx + r * math.cos(a):.2f},{cy + r * math.sin(a):.2f}")
    return f'<polygon points="{" ".join(pts)}"/><circle cx="12" cy="12" r="3.2"/>'


ICONS = {
    "home": '<path d="M3.5 10.5 12 3.5l8.5 7"/><path d="M5.5 9v11h4.5v-6h4v6h4.5V9"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>'
                '<circle cx="8.5" cy="14.5" r="0.6" fill="{c}"/><circle cx="12" cy="14.5" r="0.6" fill="{c}"/>'
                '<circle cx="15.5" cy="14.5" r="0.6" fill="{c}"/>',
    "logs": '<rect x="3.5" y="3.5" width="17" height="17" rx="2.5"/><path d="M7.5 8.5h9M7.5 12h9M7.5 15.5h5.5"/>',
    "settings": _gear(),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r="0.9" fill="{c}" stroke="none"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "folder-open": '<path d="M3.5 18.5V6A1.5 1.5 0 0 1 5 4.5h4l2 2h7.5A1.5 1.5 0 0 1 20 8v2"/>'
                   '<path d="M3.5 18.5 6 11h15.5l-2.6 7.5z"/>',
    "folder": '<path d="M3.5 7A1.5 1.5 0 0 1 5 5.5h4l2 2h8A1.5 1.5 0 0 1 20.5 9v9a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 18z"/>',
    "save": '<path d="M5 3.5h11l3.5 3.5v12A1.5 1.5 0 0 1 18 20.5H6A1.5 1.5 0 0 1 4.5 19V5A1.5 1.5 0 0 1 6 3.5z"/>'
            '<path d="M8 3.5v4.5h7V3.5M7.5 20.5v-6.5h9v6.5"/>',
    "export": '<path d="M12 14.5V3.5M7.5 8 12 3.5 16.5 8"/><path d="M4.5 13v5.5A2 2 0 0 0 6.5 20.5h11a2 2 0 0 0 2-2V13"/>',
    "import": '<path d="M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5"/><path d="M4.5 13v5.5A2 2 0 0 0 6.5 20.5h11a2 2 0 0 0 2-2V13"/>',
    "play": '<path d="M7.5 4.8v14.4a.8.8 0 0 0 1.2.7l11.3-7.2a.8.8 0 0 0 0-1.4L8.7 4.1a.8.8 0 0 0-1.2.7z" fill="{c}"/>',
    "play-outline": '<path d="M7.5 4.8v14.4a.8.8 0 0 0 1.2.7l11.3-7.2a.8.8 0 0 0 0-1.4L8.7 4.1a.8.8 0 0 0-1.2.7z"/>',
    "pause": '<rect x="6" y="4.5" width="4" height="15" rx="1" fill="{c}"/><rect x="14" y="4.5" width="4" height="15" rx="1" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2" fill="{c}"/>',
    "stop-circle": '<circle cx="12" cy="12" r="9"/><rect x="8.5" y="8.5" width="7" height="7" rx="1.2" fill="{c}"/>',
    "history": '<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.5"/><path d="M3.5 3.5v5h5"/><path d="M12 7.5V12l3 2"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "minimize": '<path d="M5.5 12h13"/>',
    "maximize": '<rect x="5.5" y="5.5" width="13" height="13" rx="1.5"/>',
    "restore": '<rect x="5" y="8" width="11" height="11" rx="1.5"/><path d="M8 8V6.5A1.5 1.5 0 0 1 9.5 5h8A1.5 1.5 0 0 1 19 6.5v8a1.5 1.5 0 0 1-1.5 1.5H16"/>',
    "close": '<path d="M6 6l12 12M18 6 6 18"/>',
    "x": '<path d="M7 7l10 10M17 7 7 17"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="3.8" ry="9"/><path d="M3 12h18"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><circle cx="9" cy="9.5" r="1.7"/>'
             '<path d="M20.5 15.5 16 11l-8.5 8.5"/>',
    "branch": '<circle cx="12" cy="5" r="2.2"/><circle cx="5.5" cy="18.5" r="2.2"/><circle cx="18.5" cy="18.5" r="2.2"/>'
              '<path d="M12 7.2v4.3M10.6 12.6l-3.8 4.1M13.4 12.6l3.8 4.1"/>',
    "discord": '<path d="M8 6.5c2.6-.9 5.4-.9 8 0 1.8 2.5 2.7 5.3 2.6 8.4-1.4 1.1-2.9 1.9-4.5 2.4l-1-1.7'
               'c-1.4.3-2.8.3-4.2 0l-1 1.7c-1.6-.5-3.1-1.3-4.5-2.4-.1-3.1.8-5.9 2.6-8.4z"/>'
               '<circle cx="9.6" cy="12" r="1.2" fill="{c}" stroke="none"/><circle cx="14.4" cy="12" r="1.2" fill="{c}" stroke="none"/>',
    "refresh": '<path d="M19.5 11a7.5 7.5 0 0 0-13.4-4.2L4.5 8.5"/><path d="M4.5 3.5v5h5"/>'
               '<path d="M4.5 13a7.5 7.5 0 0 0 13.4 4.2l1.6-1.7"/><path d="M19.5 20.5v-5h-5"/>',
    "type": '<path d="M5 7V4.5h14V7M12 4.5v15M9 19.5h6"/>',
    "keyboard": '<rect x="2.5" y="6" width="19" height="12" rx="2"/>'
                '<path d="M6 9.5h.01M9 9.5h.01M12 9.5h.01M15 9.5h.01M18 9.5h.01M6.5 12.5h.01M17.5 12.5h.01M8 15h8"/>',
    "mouse": '<rect x="6.5" y="3" width="11" height="18" rx="5.5"/><path d="M12 7v3.5"/>',
    "pointer": '<path d="M5.5 3.5 18 10.2l-5.6 1.6-2.4 5.7z" fill="{c}"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "camera": '<path d="M4.5 7.5H8l1.8-2.5h4.4L16 7.5h3.5a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18V9a1.5 1.5 0 0 1 1.5-1.5z"/>'
              '<circle cx="12" cy="13" r="3.5"/>',
    "clipboard": '<rect x="5" y="4.5" width="14" height="16.5" rx="2"/><rect x="8.5" y="2.5" width="7" height="4" rx="1.2"/>',
    "terminal": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9.5 10 12.5 7 15.5M12.5 15.5h4.5"/>',
    "message": '<path d="M4.5 5h15A1.5 1.5 0 0 1 21 6.5v9a1.5 1.5 0 0 1-1.5 1.5H9.5L5 20.5V17h-.5A1.5 1.5 0 0 1 3 15.5v-9A1.5 1.5 0 0 1 4.5 5z"/>',
    "variable": '<path d="M8 4.5C6 4.5 6.5 7 6 9s-1.5 3-2.5 3c1 0 2 1 2.5 3s0 4.5 2 4.5"/>'
                '<path d="M16 4.5c2 0 1.5 2.5 2 4.5s1.5 3 2.5 3c-1 0-2 1-2.5 3s0 4.5-2 4.5"/><path d="M10 9.5l4 5M14 9.5l-4 5"/>',
    "workflow": '<rect x="3.5" y="3.5" width="7" height="6" rx="1.5"/><rect x="13.5" y="14.5" width="7" height="6" rx="1.5"/>'
                '<path d="M7 9.5v3.5a2.5 2.5 0 0 0 2.5 2.5h4"/>',
    "octagon": '<path d="M8.3 3h7.4L21 8.3v7.4L15.7 21H8.3L3 15.7V8.3z"/><path d="M12 8v5"/><circle cx="12" cy="16.3" r="0.9" fill="{c}" stroke="none"/>',
    "trash": '<path d="M4 6.5h16M9.5 6.5V4.5h5v2M6.5 6.5l1 13.5h9l1-13.5"/><path d="M10 10.5v6M14 10.5v6"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5V5A1.5 1.5 0 0 0 14 3.5H5A1.5 1.5 0 0 0 3.5 5v9A1.5 1.5 0 0 0 5 15.5h3.5"/>',
    "edit": '<path d="M4 20h4L19 9a2.1 2.1 0 0 0-3-3L5 17z"/><path d="M14 8l2 2"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 20.5 20.5"/>',
    "zoom-in": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 20.5 20.5M10.5 7.5v6M7.5 10.5h6"/>',
    "zoom-out": '<path d="M5.5 12h13"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "chevron-up": '<path d="M6 15l6-6 6 6"/>',
    "chevron-right": '<path d="M9 6l6 6-6 6"/>',
    "chevron-left": '<path d="M15 6l-6 6 6 6"/>',
    "check": '<path d="M5 12.5 9.5 17 19 7.5"/>',
    "check-bold": '<path d="M5 12.5 9.5 17 19 7.5" stroke-width="3"/>',
    "check-circle": '<circle cx="12" cy="12" r="9.5" fill="{c}" stroke="none"/><path d="M7.8 12.3l2.8 2.8 5.6-5.6" stroke="#FFFFFF" stroke-width="2.2"/>',
    "x-circle": '<circle cx="12" cy="12" r="9.5" fill="{c}" stroke="none"/><path d="M9 9l6 6M15 9l-6 6" stroke="#FFFFFF" stroke-width="2.2"/>',
    "info-circle": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r="0.9" fill="{c}" stroke="none"/>',
    "alert": '<path d="M12 3.5 21.5 20h-19z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.2" r="0.9" fill="{c}" stroke="none"/>',
    "play-circle": '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l5.5-3.5z" fill="{c}"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M4.6 4.6l1.4 1.4M18 18l1.4 1.4M2.5 12h2M19.5 12h2M4.6 19.4 6 18M18 6l1.4-1.4"/>',
    "moon": '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z" fill="{c}"/>',
    "dots": '<circle cx="5.5" cy="12" r="1.5" fill="{c}" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="{c}" stroke="none"/>'
            '<circle cx="18.5" cy="12" r="1.5" fill="{c}" stroke="none"/>',
    "dots-v": '<circle cx="12" cy="5.5" r="1.5" fill="{c}" stroke="none"/><circle cx="12" cy="12" r="1.5" fill="{c}" stroke="none"/>'
              '<circle cx="12" cy="18.5" r="1.5" fill="{c}" stroke="none"/>',
    "move": '<path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
    "fit": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
    "layout": '<rect x="9" y="3" width="6" height="4.5" rx="1"/><rect x="3" y="16.5" width="6" height="4.5" rx="1"/>'
              '<rect x="15" y="16.5" width="6" height="4.5" rx="1"/><path d="M12 7.5V12M6 16.5V12h12v4.5"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "crosshair": '<circle cx="12" cy="12" r="8"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/>',
    "crop": '<path d="M6 2.5V18h15.5"/><path d="M2.5 6H18v15.5"/>',
    "bell": '<path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.2 0 1.8-.8 1.8-1.7 0-1.4-1.1-1.6-1.1-2.8 0-1 .8-1.6 1.8-1.6h2A4 4 0 0 0 20.5 10C20.5 6.4 16.7 3.5 12 3.5z"/>'
               '<circle cx="7.5" cy="11" r="1.1" fill="{c}" stroke="none"/><circle cx="10" cy="7.3" r="1.1" fill="{c}" stroke="none"/>'
               '<circle cx="14.5" cy="7.3" r="1.1" fill="{c}" stroke="none"/>',
    "link": '<path d="M10 14a4.5 4.5 0 0 0 6.4 0l3-3a4.5 4.5 0 0 0-6.4-6.4l-1 1"/><path d="M14 10a4.5 4.5 0 0 0-6.4 0l-3 3a4.5 4.5 0 0 0 6.4 6.4l1-1"/>',
    "power": '<path d="M12 3v8.5"/><path d="M7 6.2a7.5 7.5 0 1 0 10 0"/>',
    "layers": '<path d="M12 3.5 21 8l-9 4.5L3 8z"/><path d="M3 12.5l9 4.5 9-4.5M3 16.5 12 21l9-4.5"/>',
    "box": '<rect x="4" y="4" width="16" height="16" rx="3"/>',
    "upload-image": '<path d="M20.5 13v5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2H11"/><path d="M17.5 2.5v7M14.5 5.5l3-3 3 3"/>'
                    '<path d="M3.5 17l5-5 4 4 2-2 6 6"/>',
    "grid": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/>'
            '<rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "flask": '<path d="M9.5 3.5h5M10.5 3.5v6L4.8 18.6A1.3 1.3 0 0 0 6 20.5h12a1.3 1.3 0 0 0 1.2-1.9L13.5 9.5v-6"/><path d="M7.5 14.5h9"/>',
    "monitor": '<rect x="2.5" y="4" width="19" height="12.5" rx="2"/><path d="M8 20.5h8M12 16.5v4"/>',
    "tray": '<path d="M3.5 13.5h5l1.5 2.5h4l1.5-2.5h5"/><path d="M5.8 5.5h12.4l2.3 8v5a1.5 1.5 0 0 1-1.5 1.5h-14A1.5 1.5 0 0 1 3.5 18.5v-5z"/>',
    "file": '<path d="M14 3.5H7A1.5 1.5 0 0 0 5.5 5v14A1.5 1.5 0 0 0 7 20.5h10a1.5 1.5 0 0 0 1.5-1.5V8z"/><path d="M14 3.5V8h4.5"/>',
    "lightning": '<path d="M13 2.5 4.5 13.5H11l-1 8 8.5-11H12z"/>',
}

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="{a2}"/><stop offset="1" stop-color="{a1}"/></linearGradient></defs>
<path d="M24 4 L44 42 L33 42 L24 23.5 L15 42 L4 42 Z" fill="url(#g)"/>
<path d="M8 42 Q24 29 40 42 L33 42 Q24 35 15 42 Z" fill="{a3}"/>
</svg>"""


# Device-pixel ratio icons are rendered at; main.py raises it on high-DPI monitors.
DPR = 2.0


def _svg(name: str, color: str, stroke_width: float = 1.8) -> bytes:
    body = ICONS.get(name, ICONS["box"]).replace("{c}", color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{stroke_width}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>').encode()


@lru_cache(maxsize=2048)
def pixmap(name: str, color: str = "#000000", size: int = 18, dpr: float = 0.0,
           stroke_width: float = 1.8) -> QPixmap:
    dpr = dpr or DPR
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(_svg(name, color, stroke_width)))
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def icon(name: str, color: str = "#000000", size: int = 18) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size))
    return ic


def render(painter: QPainter, name: str, rect: QRectF, color: str, stroke_width: float = 1.8) -> None:
    QSvgRenderer(QByteArray(_svg(name, color, stroke_width))).render(painter, rect)


@lru_cache(maxsize=32)
def logo_pixmap(accent: str, size: int = 40) -> QPixmap:
    from .theme import mix
    svg = LOGO_SVG.format(a1=accent, a2=mix(accent, "#FFFFFF", 0.45), a3=mix(accent, "#FFFFFF", 0.7))
    dpr = DPR
    px = QPixmap(int(size * dpr), int(size * dpr))
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    px.setDevicePixelRatio(dpr)
    return px


def app_icon(accent: str = "#2F6BFF") -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(logo_pixmap(accent, s))
    return ic
