"""Reusable themed widgets."""
from __future__ import annotations

import weakref
from typing import Callable

from PyQt5.QtCore import (QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt,
                          pyqtProperty, pyqtSignal)
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (QAbstractButton, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QSlider, QToolButton,
                             QVBoxLayout, QWidget, QGraphicsDropShadowEffect)

from . import icons, theme

# ----------------------------------------------------------- screen fitting
def available_rect(widget=None):
    """Available geometry of the screen showing ``widget`` (or the primary one)."""
    from PyQt5.QtGui import QGuiApplication
    scr = None
    w = widget
    while w is not None and scr is None:
        handle = w.windowHandle() if w.isWindow() else None
        scr = handle.screen() if handle is not None else None
        w = w.parentWidget()
    if scr is None and widget is not None:
        scr = QGuiApplication.screenAt(widget.mapToGlobal(widget.rect().center()))
    return (scr or QGuiApplication.primaryScreen()).availableGeometry()


def fit_to_screen(dialog, width: int, height: int = 0, min_width: int = 0) -> None:
    """Size a dialog to (width, height) but never beyond ~92% of its screen."""
    a = available_rect(dialog.parentWidget() or dialog)
    max_w, max_h = int(a.width() * 0.94), int(a.height() * 0.9)
    if min_width:
        dialog.setMinimumWidth(min(min_width, max_w))
    dialog.setMaximumSize(max(max_w, 200), max(max_h, 200))
    w = min(max(width, dialog.minimumSizeHint().width()), max_w)
    h = min(height or dialog.sizeHint().height(), max_h)
    dialog.resize(w, h)


# ----------------------------------------------------------- themed icons
_ICON_BINDINGS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def set_icon(widget, name: str, color: str = "text_muted", size: int = 18) -> None:
    """Assign an icon whose colour follows the theme. ``color`` is a palette attr or hex."""
    _ICON_BINDINGS[widget] = (name, color, size)
    _apply_icon(widget, name, color, size)


def _apply_icon(widget, name, color, size):
    p = theme.palette()
    c = color if color.startswith("#") else getattr(p, color, p.text_muted)
    if isinstance(widget, QLabel):
        widget.setPixmap(icons.pixmap(name, c, size))
    else:
        widget.setIcon(icons.icon(name, c, size))
        widget.setIconSize(QSize(size, size))


def refresh_icons() -> None:
    for w, (name, color, size) in list(_ICON_BINDINGS.items()):
        try:
            _apply_icon(w, name, color, size)
        except RuntimeError:
            pass


def button(text: str = "", icon_name: str = "", variant: str = "", color: str = None,
           size: int = 16, tooltip: str = "", slot: Callable = None) -> QPushButton:
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    if icon_name:
        if color is None:
            color = {"primary": "#FFFFFF", "danger": "#FFFFFF", "chrome": "chrome_text",
                     "outline": "accent", "link": "accent"}.get(variant, "text_muted")
        set_icon(b, icon_name, color, size)
    if tooltip:
        b.setToolTip(tooltip)
    if slot:
        b.clicked.connect(slot)
    b.setCursor(Qt.PointingHandCursor)
    return b


def tool_button(icon_name: str, tooltip: str = "", variant: str = "tool", color: str = "text_muted",
                size: int = 18, checkable: bool = False, slot: Callable = None) -> QToolButton:
    b = QToolButton()
    b.setProperty("variant", variant)
    set_icon(b, icon_name, color, size)
    b.setToolTip(tooltip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoRaise(True)
    if slot:
        b.clicked.connect(slot)
    return b


def icon_label(name: str, color: str = "text_muted", size: int = 18) -> QLabel:
    lab = QLabel()
    lab.setFixedSize(size + 2, size + 2)
    lab.setAlignment(Qt.AlignCenter)
    set_icon(lab, name, color, size)
    return lab


def label(text: str = "", obj: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if obj:
        lab.setObjectName(obj)
    lab.setWordWrap(wrap)
    return lab


def divider(vertical: bool = False) -> QFrame:
    f = QFrame()
    f.setObjectName("VDivider" if vertical else "Divider")
    return f


def hbox(*widgets, spacing=8, margins=(0, 0, 0, 0), stretch_at=None) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for i, w in enumerate(widgets):
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, int):
            lay.addSpacing(w)
        elif hasattr(w, "addWidget") and not isinstance(w, QWidget):
            lay.addLayout(w)
        else:
            lay.addWidget(w)
    return lay


def vbox(*widgets, spacing=8, margins=(0, 0, 0, 0)) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, int):
            lay.addSpacing(w)
        elif hasattr(w, "addWidget") and not isinstance(w, QWidget):
            lay.addLayout(w)
        else:
            lay.addWidget(w)
    return lay


def shadow(widget: QWidget, blur: int = 24, y: int = 4, alpha: int = 28) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, y)
    c = QColor(theme.palette().shadow)
    c.setAlpha(alpha)
    eff.setColor(c)
    widget.setGraphicsEffect(eff)


# ----------------------------------------------------------- toggle switch
class ToggleSwitch(QAbstractButton):
    def __init__(self, checked: bool = False, parent=None, small: bool = False):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self._w, self._h = (34, 19) if small else (40, 22)
        self.setFixedSize(self._w, self._h)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on):  # noqa: N802 - keep Qt naming
        super().setChecked(on)
        self._pos = 1.0 if on else 0.0
        self.update()

    def get_knob(self):
        return self._pos

    def set_knob(self, v):
        self._pos = v
        self.update()

    knob = pyqtProperty(float, get_knob, set_knob)

    def sizeHint(self):
        return QSize(self._w, self._h)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        off = QColor(pal.border_strong)
        on = QColor(pal.success if self.property("tone") == "success" else pal.accent)
        t = self._pos
        track = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                       int(off.blue() + (on.blue() - off.blue()) * t))
        if not self.isEnabled():
            track.setAlpha(110)
        r = self.rect().adjusted(0, 0, 0, 0)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(r), r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = 3 + (r.width() - d - 6) * t
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x, 3, d, d))


# ------------------------------------------------------------ status pill
class StatusPill(QLabel):
    """Rounded status chip, e.g. 'Completed Successfully'."""
    TONES = {"success": "success", "danger": "danger", "warning": "warning", "info": "accent", "neutral": "text_muted"}

    def __init__(self, text: str = "", tone: str = "neutral", icon_name: str = ""):
        super().__init__()
        self._tone, self._icon, self._text = tone, icon_name, text
        self.setMinimumHeight(32)
        self.set(text, tone, icon_name)

    def set(self, text: str, tone: str = "neutral", icon_name: str = "") -> None:
        self._tone, self._icon, self._text = tone, icon_name, text
        fm = self.fontMetrics()
        self.setMinimumWidth(fm.horizontalAdvance(text) + (48 if icon_name else 24))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        c = getattr(pal, self.TONES.get(self._tone, "text_muted"))
        bg = QColor(theme.mix(c, pal.surface, 0.86 if not pal.dark else 0.78))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(theme.mix(c, pal.surface, 0.6)), 1))
        p.setBrush(bg)
        p.drawRoundedRect(r, 8, 8)
        x = 10
        if self._icon:
            icons.render(p, self._icon, QRectF(x, (r.height() - 18) / 2 + 0.5, 18, 18), c)
            x += 26
        f = theme.font(13, 63)
        p.setFont(f)
        p.setPen(QColor(pal.text))
        p.drawText(QRectF(x, 0, r.width() - x - 8, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self._text)


class Dot(QWidget):
    def __init__(self, color: str = "success", size: int = 9):
        super().__init__()
        self._color, self._size = color, size
        self.setFixedSize(size + 2, size + 2)

    def set_color(self, color: str):
        self._color = color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        c = QColor(self._color if self._color.startswith("#") else getattr(pal, self._color))
        p.setPen(Qt.NoPen)
        halo = QColor(c)
        halo.setAlpha(60)
        p.setBrush(halo)
        p.drawEllipse(QRectF(0, 0, self._size + 2, self._size + 2))
        p.setBrush(c)
        p.drawEllipse(QRectF(1.5, 1.5, self._size - 1, self._size - 1))


# ------------------------------------------------------------ search box
class SearchBox(QLineEdit):
    def __init__(self, placeholder: str = "Search…"):
        super().__init__()
        self.setObjectName("Search")
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self._icon = QLabel(self)
        set_icon(self._icon, "search", "text_subtle", 16)
        self._icon.setFixedSize(18, 18)
        self.setMinimumHeight(36)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._icon.move(10, (self.height() - 18) // 2)


# ---------------------------------------------------------- duration edit
UNITS = [("s", "seconds", 1.0), ("m", "minutes", 60.0), ("h", "hours", 3600.0)]


class CleanSpin(QDoubleSpinBox):
    def textFromValue(self, v):
        t = f"{v:.{self.decimals()}f}"
        return t.rstrip("0").rstrip(".") if "." in t else t


class DurationEdit(QWidget):
    """A number + unit picker whose value is always expressed in seconds."""
    valueChanged = pyqtSignal(float)

    def __init__(self, seconds: float = 0.0, unit: str = ""):
        super().__init__()
        self.spin = CleanSpin()
        self.spin.setDecimals(2)
        self.spin.setRange(0, 10_000_000)
        self.spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.unit = QComboBox()
        for key, name, _ in UNITS:
            self.unit.addItem(name, key)
        self.unit.setFixedWidth(118)
        lay = hbox(self.spin, self.unit, spacing=8)
        self.setLayout(lay)
        self._block = False
        self.set_seconds(seconds, unit)
        self.spin.valueChanged.connect(self._emit)
        self.unit.currentIndexChanged.connect(self._unit_changed)

    def _factor(self) -> float:
        return UNITS[max(0, self.unit.currentIndex())][2]

    def set_seconds(self, seconds: float, unit: str = "") -> None:
        self._block = True
        seconds = float(seconds or 0)
        if not unit:
            unit = "h" if seconds and seconds % 3600 == 0 else "m" if seconds >= 120 and seconds % 60 == 0 else "s"
        idx = next((i for i, u in enumerate(UNITS) if u[0] == unit), 0)
        self.unit.setCurrentIndex(idx)
        self.spin.setValue(seconds / UNITS[idx][2])
        self._block = False

    def seconds(self) -> float:
        return round(self.spin.value() * self._factor(), 3)

    def _unit_changed(self):
        self._emit()

    def _emit(self, *_):
        if not self._block:
            self.valueChanged.emit(self.seconds())


class SliderField(QWidget):
    valueChanged = pyqtSignal(int)

    def __init__(self, value: int, minimum: int = 0, maximum: int = 100, suffix: str = "%"):
        super().__init__()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(minimum), int(maximum))
        self.slider.setValue(int(value))
        self.value_label = QLabel()
        self.value_label.setFixedWidth(44)
        self.value_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.value_label.setObjectName("H3")
        self._suffix = suffix
        self._sync(self.slider.value())
        self.slider.valueChanged.connect(self._sync)
        self.slider.valueChanged.connect(self.valueChanged)
        self.setLayout(hbox(self.slider, self.value_label, spacing=12))

    def _sync(self, v):
        self.value_label.setText(f"{v}{self._suffix}")


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, text: str = "", action: QWidget = None):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        ic = icon_label(icon_name, "text_subtle", 40)
        ic.setFixedSize(48, 48)
        t = label(title, "H3")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(ic, 0, Qt.AlignCenter)
        lay.addWidget(t)
        if text:
            s = label(text, "Muted", wrap=True)
            s.setAlignment(Qt.AlignCenter)
            s.setMaximumWidth(360)
            lay.addWidget(s, 0, Qt.AlignCenter)
        if action:
            lay.addSpacing(6)
            lay.addWidget(action, 0, Qt.AlignCenter)


class IconBadge(QWidget):
    """Coloured rounded square with an icon (used in headers / list items)."""

    def __init__(self, icon_name: str, color: str, size: int = 36, radius: int = 9):
        super().__init__()
        self._icon, self._color, self._size, self._radius = icon_name, color, size, radius
        self.setFixedSize(size, size)

    def set(self, icon_name: str, color: str):
        self._icon, self._color = icon_name, color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(self._color)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(self.rect()), self._radius, self._radius)
        s = self._size * 0.56
        icons.render(p, self._icon, QRectF((self._size - s) / 2, (self._size - s) / 2, s, s), "#FFFFFF", 2.0)


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def fill_combo(combo: QComboBox, options, disabled=None, current=None) -> None:
    """Add (value, text) options; values in ``disabled`` ({value: reason}) are listed
    greyed out with the reason as tooltip, e.g. PyDirectInput on macOS.

    A disabled value that is already selected (a workflow made on Windows) stays
    shown so the step is not silently changed; it runs with the fallback engine.
    """
    from .. import compat
    disabled = disabled or {}
    model = combo.model()
    for val, text in options:
        if val in disabled:
            combo.addItem(f"{text} ({compat.WINDOWS_ONLY})", val)
            item = model.item(combo.count() - 1) if hasattr(model, "item") else None
            if item is not None:
                item.setEnabled(False)
                item.setToolTip(disabled[val])
        else:
            combo.addItem(text, val)
    if current is not None:
        combo.setCurrentIndex(max(0, combo.findData(current)))
