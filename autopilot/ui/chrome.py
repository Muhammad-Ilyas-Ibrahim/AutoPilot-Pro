"""Application chrome: integrated title bar, sidebar navigation, background.

The integrated title bar keeps native Windows behaviour (Aero Snap, shadows,
resize borders, minimise/maximise animations) by keeping WS_THICKFRAME and
WS_CAPTION and removing only the non-client area in WM_NCCALCSIZE.
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PyQt5.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                             QVBoxLayout, QWidget)

from .. import APP_NAME, APP_TAGLINE
from . import icons, theme
from .widgets import Dot, button, hbox, set_icon, tool_button, vbox

# ------------------------------------------------------------- win32 bits
WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084
HTCLIENT, HTCAPTION = 1, 2
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 10, 11, 12, 13, 14, 15, 16, 17
GWL_STYLE = -16
WS_CAPTION, WS_THICKFRAME, WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00020000, 0x00010000, 0x00080000
SWP_FLAGS = 0x0001 | 0x0002 | 0x0004 | 0x0020   # NOSIZE | NOMOVE | NOZORDER | FRAMECHANGED


class MARGINS(ctypes.Structure):
    _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


def enable_native_frame(widget) -> bool:
    if sys.platform != "win32":
        return False
    try:
        hwnd = int(widget.winId())
        u32 = ctypes.windll.user32
        u32.GetWindowLongW.restype = ctypes.c_long
        style = u32.GetWindowLongW(hwnd, GWL_STYLE)
        u32.SetWindowLongW(hwnd, GWL_STYLE, style | WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX
                           | WS_MAXIMIZEBOX | WS_SYSMENU)
        ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(MARGINS(0, 0, 0, 1)))
        u32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_FLAGS)
        return True
    except Exception:
        return False


def handle_native_event(widget, message, title_bar, border: int = 6):
    """Returns (handled, result) for nativeEvent."""
    try:
        msg = wintypes.MSG.from_address(int(message))
    except Exception:
        return False, 0
    u32 = ctypes.windll.user32
    if msg.message == WM_NCCALCSIZE:
        if msg.wParam:
            if u32.IsZoomed(msg.hWnd):
                params = NCCALCSIZE_PARAMS.from_address(msg.lParam)
                try:
                    dpi = u32.GetDpiForWindow(msg.hWnd)
                    fx = u32.GetSystemMetricsForDpi(32, dpi) + u32.GetSystemMetricsForDpi(92, dpi)
                    fy = u32.GetSystemMetricsForDpi(33, dpi) + u32.GetSystemMetricsForDpi(92, dpi)
                except Exception:
                    fx = u32.GetSystemMetrics(32) + u32.GetSystemMetrics(92)
                    fy = u32.GetSystemMetrics(33) + u32.GetSystemMetrics(92)
                r = params.rgrc[0]
                r.left += fx
                r.right -= fx
                r.top += fy
                r.bottom -= fy
            return True, 0
        return False, 0
    if msg.message == WM_NCHITTEST:
        pos = QCursor.pos()
        g = widget.frameGeometry()
        x, y = pos.x() - g.x(), pos.y() - g.y()
        w, h = g.width(), g.height()
        if not widget.isMaximized():
            left, right = x < border, x > w - border
            top, bottom = y < border, y > h - border
            if top and left:
                return True, HTTOPLEFT
            if top and right:
                return True, HTTOPRIGHT
            if bottom and left:
                return True, HTBOTTOMLEFT
            if bottom and right:
                return True, HTBOTTOMRIGHT
            if left:
                return True, HTLEFT
            if right:
                return True, HTRIGHT
            if top:
                return True, HTTOP
            if bottom:
                return True, HTBOTTOM
        local = title_bar.mapFromGlobal(pos)
        if title_bar.rect().contains(local):
            child = title_bar.childAt(local)
            if child is None or child.property("drag") or isinstance(child, (QLabel, Dot)):
                return True, HTCAPTION
        return False, 0
    return False, 0


# ------------------------------------------------------------- title bar
class TitleBar(QFrame):
    def __init__(self, custom_frame: bool):
        super().__init__()
        self.setObjectName("TitleBar")
        self.setFixedHeight(78)
        self.logo = QLabel()
        self.logo.setFixedSize(48, 44)
        self.title = QLabel(APP_NAME)
        self.title.setObjectName("AppTitle")
        self.tagline = QLabel(APP_TAGLINE)
        self.tagline.setObjectName("AppTagline")
        names = vbox(self.title, self.tagline, spacing=0)

        self.level = -1
        self.tall = True
        self.b_new = button("New Workflow", "plus", "primary", size=16)
        self.b_open = button("Open", "folder-open", "chrome")
        self.b_save = button("Save", "save", "chrome")
        self.b_export = button("Export", "export", "chrome")
        self.b_import = button("Import", "import", "chrome")
        for b in (self.b_new, self.b_open, self.b_save, self.b_export, self.b_import):
            b.setMinimumHeight(40)
        self.labels = {self.b_new: "New Workflow", self.b_open: "Open", self.b_save: "Save",
                       self.b_export: "Export", self.b_import: "Import"}
        tips = {self.b_new: "New workflow (Ctrl+N)", self.b_open: "Open a saved workflow",
                self.b_save: "Save (Ctrl+S)", self.b_export: "Export to a file (Ctrl+E)",
                self.b_import: "Import from a file (Ctrl+O)"}
        for b, t in tips.items():
            b.setToolTip(t)

        self.dot = Dot("success", 10)
        self.status = QLabel("Ready")
        self.status.setObjectName("StatusText")
        self.status.setMinimumWidth(70)
        sep = QFrame()
        self.sep = sep
        sep.setFixedSize(1, 30)
        sep.setStyleSheet("background: rgba(255,255,255,0.14);")
        self.b_run = button("Run", "play", "primary", size=16)
        self.b_run.setMinimumSize(96, 40)
        self.b_pause = button("", "pause", "chrome", tooltip="Pause (F6)")
        self.b_pause.setFixedSize(40, 40)
        self.b_pause.setVisible(False)
        self.b_history = tool_button("history", "Execution history", "titlebtn", "chrome_text", 22)
        self.b_history.setFixedSize(40, 40)

        lay = QHBoxLayout(self)
        self.lay = lay
        lay.setContentsMargins(22, 0, 10, 0)
        lay.setSpacing(12)
        lay.addWidget(self.logo)
        lay.addLayout(names)
        self.gap = lay.count()
        lay.addSpacing(30)
        for b in (self.b_new, self.b_open, self.b_save, self.b_export, self.b_import):
            lay.addWidget(b)
        lay.addStretch(1)
        lay.addWidget(self.dot)
        lay.addWidget(self.status)
        lay.addWidget(sep)
        lay.addWidget(self.b_pause)
        lay.addWidget(self.b_run)
        lay.addWidget(self.b_history)
        self.win_buttons = []
        if custom_frame:
            lay.addSpacing(8)
            self.b_min = tool_button("minimize", "Minimise", "titlebtn", "chrome_text", 18)
            self.b_max = tool_button("maximize", "Maximise", "titlebtn", "chrome_text", 16)
            self.b_close = tool_button("close", "Close", "titlebtn", "chrome_text", 18)
            self.b_close.setObjectName("CloseBtn")
            for b in (self.b_min, self.b_max, self.b_close):
                b.setFixedSize(42, 36)
                lay.addWidget(b)
                self.win_buttons.append(b)
        self.apply_theme()

    def apply_theme(self):
        s = 44 if self.tall else 34
        self.logo.setFixedSize(s + 4, s)
        self.logo.setPixmap(icons.logo_pixmap(theme.palette().accent, s))

    def set_density(self, level: int, tall: bool) -> None:
        """0 = full, 1 = no tagline / short labels, 2 = icon-only buttons, 3 = minimal."""
        if level == self.level and tall == self.tall:
            return
        self.level, self.tall = level, tall
        self.setFixedHeight(78 if tall else 60)
        h = 40 if tall else 34
        self.tagline.setVisible(level == 0 and tall)
        self.title.setVisible(level < 3)
        self.status.setVisible(level < 3)
        self.sep.setVisible(level < 3)
        spacer = self.lay.itemAt(self.gap)
        if spacer is not None and spacer.spacerItem():
            spacer.spacerItem().changeSize(30 if level == 0 else 14 if level == 1 else 6, 0)
        for b, text in self.labels.items():
            if b is self.b_new:
                b.setText(text if level == 0 else "New" if level < 3 else "")
                b.setMinimumWidth(156 if level == 0 else 0)
            else:
                b.setText(text if level < 2 else "")
            b.setMinimumHeight(h)
            b.setMaximumHeight(h)
            if not b.text():
                b.setFixedWidth(h + 4)
            else:
                b.setMinimumWidth(156 if (b is self.b_new and level == 0) else 0)
                b.setMaximumWidth(16777215)
        self.b_run.setMinimumSize(96 if level < 2 else 76, h)
        self.b_run.setMaximumHeight(h)
        for b in (self.b_pause, self.b_history):
            b.setFixedSize(h, h)
        self.lay.setContentsMargins(22 if level < 2 else 12, 0, 6, 0)
        self.lay.setSpacing(12 if level < 2 else 8)
        self.lay.invalidate()
        self.apply_theme()

    def set_maximized(self, on: bool):
        if self.win_buttons:
            set_icon(self.b_max, "restore" if on else "maximize", "chrome_text", 16)
            self.b_max.setToolTip("Restore" if on else "Maximise")


# --------------------------------------------------------------- sidebar
NAV = [("workflows", "Workflows", "home"), ("schedules", "Schedules", "calendar"),
       ("logs", "Execution Logs", "logs"), ("settings", "Settings", "settings"), ("about", "About", "info")]


class _ModeSwitch(QWidget):
    changed = pyqtSignal(str)

    def __init__(self, mode: str):
        super().__init__()
        self.setFixedSize(90, 36)
        self.mode = mode
        self.compact = False
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Light / dark mode")

    def set_mode(self, m):
        self.mode = m
        self.update()

    def set_compact(self, on: bool):
        self.compact = on
        self.setFixedSize(40 if on else 90, 36)
        self.update()

    def mousePressEvent(self, e):
        if self.compact:
            m = "dark" if self.mode == "light" else "light"
        else:
            m = "light" if e.pos().x() < self.width() / 2 else "dark"
        if m != self.mode:
            self.mode = m
            self.update()
            self.changed.emit(m)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.mix(pal.chrome, "#FFFFFF", 0.12)), 1))
        p.setBrush(QColor(pal.chrome_button))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if self.compact:
            s = 18
            icons.render(p, "moon" if self.mode == "dark" else "sun",
                         QRectF(r.center().x() - s / 2, r.center().y() - s / 2, s, s), pal.chrome_text)
            return
        half = r.width() / 2
        knob = QRectF(r.left() + 3 + (half if self.mode == "dark" else 0), r.top() + 3, half - 6, r.height() - 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal.accent))
        p.drawRoundedRect(knob, knob.height() / 2, knob.height() / 2)
        s = 18
        icons.render(p, "sun", QRectF(r.left() + half / 2 - s / 2, r.center().y() - s / 2, s, s),
                     "#FFFFFF" if self.mode == "light" else pal.chrome_muted)
        icons.render(p, "moon", QRectF(r.left() + half * 1.5 - s / 2 - 1, r.center().y() - s / 2, s, s),
                     "#FFFFFF" if self.mode == "dark" else pal.chrome_muted)


class Sidebar(QWidget):
    navigate = pyqtSignal(str)
    mode_changed = pyqtSignal(str)
    theme_changed = pyqtSignal(str)

    def __init__(self, mode: str, theme_name: str):
        super().__init__()
        self.setObjectName("Sidebar")
        self.setFixedWidth(212)
        self.compact = False
        self.buttons = {}
        self.group = QButtonGroup(self)
        lay = QVBoxLayout(self)
        self.lay = lay
        lay.setContentsMargins(14, 22, 14, 18)
        lay.setSpacing(6)
        for key, text, ic in NAV:
            b = QPushButton("  " + text)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(46)
            set_icon(b, ic, "chrome_text", 20)
            b.clicked.connect(lambda _, k=key: self.navigate.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        self.mode = _ModeSwitch(mode)
        self.mode.changed.connect(self.mode_changed)
        tl = QLabel("Theme")
        self.theme_label = tl
        tl.setStyleSheet("font-size: 14px; font-weight: 500;")
        lay.addLayout(hbox(tl, None, self.mode, margins=(4, 0, 0, 0)))
        lay.addSpacing(8)
        self.theme = QComboBox()
        self.theme.setObjectName("ChromeCombo")
        self.theme.setMinimumHeight(40)
        for name, color in theme.ACCENTS.items():
            self.theme.addItem(icons.icon("palette", color, 18), name, name)
        self.theme.setCurrentIndex(max(0, self.theme.findData(theme_name)))
        self.theme.currentIndexChanged.connect(lambda _: self.theme_changed.emit(self.theme.currentData()))
        lay.addWidget(self.theme)
        self.buttons["workflows"].setChecked(True)

    def set_compact(self, on: bool) -> None:
        if on == self.compact:
            return
        self.compact = on
        self.setFixedWidth(68 if on else 212)
        self.lay.setContentsMargins(10 if on else 14, 18 if on else 22, 10 if on else 14, 14 if on else 18)
        for key, text, _ in NAV:
            b = self.buttons[key]
            b.setText("" if on else "  " + text)
            b.setToolTip(text if on else "")
            b.setStyleSheet("padding: 10px 0px; text-align: center;" if on else "")
        self.theme_label.setVisible(not on)
        self.theme.setVisible(not on)
        self.mode.set_compact(on)

    def select(self, key: str):
        if key in self.buttons:
            self.buttons[key].setChecked(True)

    def refresh_icons(self):
        for key, _, ic in NAV:
            set_icon(self.buttons[key], ic, "chrome_text" if not self.buttons[key].isChecked() else "#FFFFFF", 20)


class AppRoot(QWidget):
    """Paints the chrome background with a subtle wave decoration."""

    def __init__(self):
        super().__init__()
        self.setObjectName("AppRoot")
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor(pal.chrome))
        g.setColorAt(1, QColor(pal.chrome_2))
        p.fillRect(self.rect(), g)
        # flowing lines in the lower-left corner (sidebar area)
        h = self.height()
        accent = QColor(pal.accent)
        for i in range(9):
            c = QColor(accent)
            c.setAlpha(max(8, 46 - i * 4))
            p.setPen(QPen(c, 1.2))
            path = QPainterPath(QPointF(-20, h - 300 + i * 14))
            path.cubicTo(QPointF(80, h - 380 + i * 10), QPointF(140, h - 190 + i * 12), QPointF(260, h - 260 + i * 16))
            p.drawPath(path)
        for i in range(7):
            c = QColor(accent)
            c.setAlpha(max(8, 40 - i * 5))
            p.setPen(QPen(c, 1.0))
            path = QPainterPath(QPointF(-20, h - 110 + i * 9))
            path.cubicTo(QPointF(70, h - 170 + i * 8), QPointF(150, h - 40 + i * 6), QPointF(260, h - 120 + i * 10))
            p.drawPath(path)
