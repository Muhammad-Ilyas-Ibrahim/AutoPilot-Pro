"""Design system: colour tokens, light/dark palettes, accent themes and the QSS.

Every colour used anywhere in the UI (including custom-painted widgets and the
flow canvas) comes from the active :class:`Palette`, so switching theme or mode
restyles the whole application consistently.
"""
from __future__ import annotations

from dataclasses import dataclass

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtGui import QColor, QFont

from .. import paths

ACCENTS = {
    "Blue Aura": "#2F6BFF",
    "Emerald": "#0E9F77",
    "Violet": "#7357F6",
    "Sunset": "#EA6A2A",
    "Rose": "#DB3F78",
    "Graphite": "#4B5A70",
}

FONT_FAMILY = "Segoe UI"
FONT_SIZE = 13          # px


def mix(c1: str, c2: str, t: float) -> str:
    """Blend c1 toward c2 by t (0..1)."""
    a, b = QColor(c1), QColor(c2)
    r = a.red() + (b.red() - a.red()) * t
    g = a.green() + (b.green() - a.green()) * t
    bl = a.blue() + (b.blue() - a.blue()) * t
    return QColor(int(r), int(g), int(bl)).name()


def rgba(c: str, alpha: float) -> str:
    q = QColor(c)
    return f"rgba({q.red()}, {q.green()}, {q.blue()}, {int(alpha * 255)})"


@dataclass
class Palette:
    name: str
    mode: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_text: str
    bg: str
    surface: str
    surface_alt: str
    surface_hover: str
    border: str
    border_strong: str
    text: str
    text_muted: str
    text_subtle: str
    input_bg: str
    canvas: str
    grid: str
    chrome: str           # title bar + sidebar
    chrome_2: str
    chrome_text: str
    chrome_muted: str
    chrome_hover: str
    chrome_button: str
    success: str
    warning: str
    danger: str
    info: str
    shadow: str

    @property
    def dark(self) -> bool:
        return self.mode == "dark"

    def q(self, attr: str) -> QColor:
        return QColor(getattr(self, attr))


def build_palette(theme: str = "Blue Aura", mode: str = "light") -> Palette:
    accent = ACCENTS.get(theme, ACCENTS["Blue Aura"])
    dark = mode == "dark"
    if theme == "Graphite" and dark:
        accent = "#7C8BA3"
    chrome = mix(accent, "#060A13", 0.86 if not dark else 0.92)
    chrome_2 = mix(accent, "#04070E", 0.90 if not dark else 0.95)
    if dark:
        base = dict(
            bg="#0C1018", surface="#141A24", surface_alt="#10151E", surface_hover="#1B2230",
            border="#232B3A", border_strong="#323C4F", text="#E7EAF0", text_muted="#9AA3B5",
            text_subtle="#6B7488", input_bg="#0F141D", canvas="#0F141C", grid="#182030",
            shadow="#000000",
        )
    else:
        base = dict(
            bg="#E9EDF3", surface="#FFFFFF", surface_alt="#F6F8FB", surface_hover="#EEF2F8",
            border="#E1E6EE", border_strong="#CBD2DE", text="#172133", text_muted="#566173",
            text_subtle="#8A94A6", input_bg="#FFFFFF", canvas="#F8FAFD", grid="#EBEFF5",
            shadow="#1B2540",
        )
    return Palette(
        name=theme, mode=mode, accent=accent,
        accent_hover=mix(accent, "#FFFFFF", 0.12),
        accent_pressed=mix(accent, "#000000", 0.15),
        accent_soft=mix(accent, base["surface"], 0.86 if not dark else 0.80),
        accent_text="#FFFFFF",
        chrome=chrome, chrome_2=chrome_2, chrome_text="#EEF2FA", chrome_muted="#93A0BA",
        chrome_hover=mix(chrome, "#FFFFFF", 0.08), chrome_button=mix(chrome, "#FFFFFF", 0.07),
        success="#1E9E62" if not dark else "#34C17D",
        warning="#D98A06" if not dark else "#F0A429",
        danger="#E03E45" if not dark else "#F2616A",
        info=accent,
        **base,
    )


class ThemeManager(QObject):
    changed = pyqtSignal(object)

    def __init__(self, theme: str, mode: str):
        super().__init__()
        self.palette = build_palette(theme, mode)

    def set(self, theme: str = None, mode: str = None) -> None:
        self.palette = build_palette(theme or self.palette.name, mode or self.palette.mode)
        self.changed.emit(self.palette)


_manager: ThemeManager = None


def manager() -> ThemeManager:
    global _manager
    if _manager is None:
        _manager = ThemeManager("Blue Aura", "light")
    return _manager


def palette() -> Palette:
    return manager().palette


def font(size: int = FONT_SIZE, weight: int = QFont.Normal) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


# ------------------------------------------------------------------ QSS

def _asset_icons(p: Palette) -> dict:
    """Render the small images QSS needs (arrows, check marks) for this palette."""
    from . import icons
    folder = paths.DATA_DIR / "ui_cache"
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for key, name, color in [
        ("chev", "chevron-down", p.text_muted), ("chev_chrome", "chevron-down", p.chrome_muted),
        ("check", "check-bold", "#FFFFFF"), ("up", "chevron-up", p.text_muted),
        ("down", "chevron-down", p.text_muted), ("close", "close", p.text_muted),
    ]:
        f = folder / f"{key}_{color.strip('#')}.png"
        if not f.exists():
            icons.pixmap(name, color, 16, max(2.0, icons.DPR)).save(str(f))
        out[key] = f.as_posix()
    return out


def stylesheet(p: Palette) -> str:
    a = _asset_icons(p)
    return f"""
* {{ font-family: "{FONT_FAMILY}"; font-size: {FONT_SIZE}px; color: {p.text}; outline: none; }}
QMainWindow, #AppRoot {{ background: {p.chrome}; }}
#ContentArea {{ background: {p.bg}; border-top-left-radius: 10px; }}
QToolTip {{ background: {p.chrome}; color: {p.chrome_text}; border: 1px solid {p.chrome_hover};
            padding: 6px 9px; border-radius: 6px; }}
QWidget#Panel, QFrame#Panel {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; }}
QFrame#Card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 10px; }}
QFrame#SoftCard {{ background: {p.surface_alt}; border: 1px solid {p.border}; border-radius: 8px; }}
QFrame#Divider {{ background: {p.border}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#VDivider {{ background: {p.border}; max-width: 1px; min-width: 1px; border: none; }}
QLabel {{ background: transparent; }}
QLabel#H1 {{ font-size: 22px; font-weight: 600; }}
QLabel#H2 {{ font-size: 17px; font-weight: 600; }}
QLabel#H3 {{ font-size: 14px; font-weight: 600; }}
QLabel#FieldLabel {{ font-size: 13px; font-weight: 600; color: {p.text}; }}
QLabel#Muted {{ color: {p.text_muted}; }}
QLabel#Subtle {{ color: {p.text_subtle}; font-size: 12px; }}
QLabel#Help {{ color: {p.text_subtle}; font-size: 12px; }}
QLabel#SectionTitle {{ color: {p.text_subtle}; font-size: 11px; font-weight: 700; letter-spacing: 0.6px; }}
QLabel#InfoBox {{ background: {p.accent_soft}; color: {p.text}; border-radius: 8px; padding: 10px 12px; }}

/* ---------------------------------------------------------------- buttons */
QPushButton, QToolButton {{
    background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 7px;
    padding: 7px 14px; color: {p.text}; font-weight: 500;
}}
QPushButton:hover, QToolButton:hover {{ background: {p.surface_hover}; border-color: {p.border_strong}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {p.border}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {p.text_subtle}; background: {p.surface_alt}; border-color: {p.border}; }}
QPushButton[variant="primary"] {{ background: {p.accent}; color: {p.accent_text}; border: 1px solid {p.accent}; font-weight: 600; }}
QPushButton[variant="primary"]:hover {{ background: {p.accent_hover}; border-color: {p.accent_hover}; }}
QPushButton[variant="primary"]:pressed {{ background: {p.accent_pressed}; }}
QPushButton[variant="primary"]:disabled {{ background: {mix(p.accent, p.surface, 0.55)}; border-color: transparent; color: #FFFFFF; }}
QPushButton[variant="danger"] {{ background: {p.danger}; color: #FFFFFF; border: 1px solid {p.danger}; font-weight: 600; }}
QPushButton[variant="danger"]:hover {{ background: {mix(p.danger, '#FFFFFF', 0.12)}; }}
QPushButton[variant="outline"] {{ background: {p.surface}; color: {p.accent}; border: 1.5px solid {p.accent}; font-weight: 600; }}
QPushButton[variant="outline"]:hover {{ background: {p.accent_soft}; }}
QPushButton[variant="ghost"], QToolButton[variant="ghost"] {{ background: transparent; border: 1px solid transparent; }}
QPushButton[variant="ghost"]:hover, QToolButton[variant="ghost"]:hover {{ background: {p.surface_hover}; }}
QPushButton[variant="link"] {{ background: transparent; border: none; color: {p.accent}; padding: 2px 4px; font-weight: 600; }}
QPushButton[variant="link"]:hover {{ text-decoration: underline; }}
QPushButton[variant="chrome"], QToolButton[variant="chrome"] {{
    background: {p.chrome_button}; color: {p.chrome_text}; border: 1px solid {mix(p.chrome, '#FFFFFF', 0.10)};
}}
QPushButton[variant="chrome"]:hover, QToolButton[variant="chrome"]:hover {{ background: {mix(p.chrome, '#FFFFFF', 0.14)}; }}
QPushButton[variant="chrome"]:disabled {{ color: {p.chrome_muted}; }}
QToolButton[variant="titlebtn"] {{ background: transparent; border: none; border-radius: 6px; padding: 6px; }}
QToolButton[variant="titlebtn"]:hover {{ background: {mix(p.chrome, '#FFFFFF', 0.12)}; }}
QToolButton#CloseBtn:hover {{ background: #E5484D; }}
QToolButton[variant="tool"] {{ background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 6px; }}
QToolButton[variant="tool"]:hover {{ background: {p.surface_hover}; }}
QToolButton[variant="tool"]:checked {{ background: {p.accent_soft}; border-color: {mix(p.accent, p.surface, 0.6)}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}

/* ---------------------------------------------------------------- inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit, QTimeEdit, QDateTimeEdit {{
    background: {p.input_bg}; border: 1px solid {p.border_strong}; border-radius: 7px;
    padding: 6px 9px; selection-background-color: {p.accent}; selection-color: #FFFFFF;
}}
QLineEdit:hover, QPlainTextEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover, QTimeEdit:hover, QDateTimeEdit:hover {{
    border-color: {mix(p.border_strong, p.text_subtle, 0.5)};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QTimeEdit:focus, QDateTimeEdit:focus, QDateEdit:focus {{ border: 1.5px solid {p.accent}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: {p.text_subtle}; background: {p.surface_alt}; }}
QLineEdit#Search {{ padding-left: 32px; background: {p.surface_alt}; }}
QComboBox {{ padding-right: 28px; }}
QComboBox::drop-down {{ border: none; width: 28px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow {{ image: url({a['chev']}); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{
    background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 8px; padding: 4px;
    selection-background-color: {p.accent_soft}; selection-color: {p.text}; outline: none;
}}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; border-radius: 5px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QTimeEdit::up-button, QDateTimeEdit::up-button, QDateEdit::up-button {{
    subcontrol-origin: border; subcontrol-position: top right; width: 20px; border: none; background: transparent; }}
QSpinBox::down-button, QDoubleSpinBox::down-button, QTimeEdit::down-button, QDateTimeEdit::down-button, QDateEdit::down-button {{
    subcontrol-origin: border; subcontrol-position: bottom right; width: 20px; border: none; background: transparent; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QTimeEdit::up-arrow, QDateTimeEdit::up-arrow, QDateEdit::up-arrow {{ image: url({a['up']}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QTimeEdit::down-arrow, QDateTimeEdit::down-arrow, QDateEdit::down-arrow {{ image: url({a['down']}); width: 10px; height: 10px; }}
QDateEdit::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 24px; }}
QDateEdit::down-arrow, QDateTimeEdit::down-arrow {{ image: url({a['chev']}); width: 12px; height: 12px; }}
QCalendarWidget QWidget {{ alternate-background-color: {p.surface_alt}; }}
QCalendarWidget QToolButton {{ border: none; background: transparent; padding: 4px 8px; }}

QCheckBox {{ spacing: 9px; background: transparent; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1.5px solid {p.border_strong}; background: {p.input_bg}; }}
QCheckBox::indicator:hover {{ border-color: {p.accent}; }}
QCheckBox::indicator:checked {{ background: {p.accent}; border-color: {p.accent}; image: url({a['check']}); }}
QRadioButton {{ spacing: 8px; background: transparent; }}

QSlider::groove:horizontal {{ height: 4px; background: {p.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {p.accent}; border: 3px solid {p.surface}; width: 12px; height: 12px;
                              margin: -7px 0; border-radius: 9px; }}
QSlider::handle:horizontal:hover {{ background: {p.accent_hover}; }}

/* ------------------------------------------------------------------ tabs */
QTabWidget::pane {{ border: none; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; font-weight: 600; }}
QTabBar::tab {{ background: transparent; border: none; padding: 9px 4px; margin-right: 18px; color: {p.text_muted};
                border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {p.text}; }}
QTabBar::tab:selected {{ color: {p.accent}; border-bottom: 2px solid {p.accent}; }}
QTabBar::close-button {{ image: url({a['close']}); subcontrol-position: right; margin-left: 4px; padding: 2px; border-radius: 4px; }}
QTabBar::close-button:hover {{ background: {p.border}; }}
QTabBar#DocTabs::tab {{ background: {p.surface_alt}; border: 1px solid {p.border}; border-bottom: none;
    border-top-left-radius: 8px; border-top-right-radius: 8px; padding: 7px 10px 7px 12px; margin-right: 4px;
    color: {p.text_muted}; min-width: 60px; }}
QTabBar#DocTabs::tab:selected {{ background: {p.surface}; color: {p.text}; border-bottom: 2px solid {p.accent}; }}
QTabBar#DocTabs::tab:hover:!selected {{ background: {p.surface_hover}; }}
QTabBar#BottomTabs::tab {{ padding: 10px 6px; margin-right: 18px; font-size: 13px; }}

/* -------------------------------------------------------- lists & tables */
QListWidget, QTreeWidget, QTableWidget, QListView, QTreeView, QTableView {{
    background: {p.surface}; border: none; alternate-background-color: {p.surface_alt};
    selection-background-color: {p.accent_soft}; selection-color: {p.text};
}}
QListWidget::item, QTreeWidget::item {{ border-radius: 7px; padding: 0px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {p.surface_hover}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {p.accent_soft}; }}
QTableWidget, QTableView {{ gridline-color: transparent; }}
QTableWidget::item, QTableView::item {{ padding: 6px 8px; border-bottom: 1px solid {p.border}; }}
QTableWidget::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {p.surface_alt}; color: {p.text_muted}; border: none; border-bottom: 1px solid {p.border};
    padding: 8px; font-weight: 600; font-size: 12px; }}
QTableCornerButton::section {{ background: {p.surface_alt}; border: none; }}

/* -------------------------------------------------------------- scrollbars */
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {rgba(p.text_subtle, 0.35)}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {rgba(p.text_subtle, 0.6)}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {rgba(p.text_subtle, 0.35)}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* -------------------------------------------------------------------- menus */
QMenu {{ background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 9px; padding: 5px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p.accent_soft}; color: {p.text}; }}
QMenu::item:disabled {{ color: {p.text_subtle}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 8px; }}
QMenu#ChromeMenu {{ background: {p.chrome}; border-color: {p.chrome_hover}; }}

QDialog {{ background: {p.surface}; }}
QMessageBox {{ background: {p.surface}; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: {rgba(p.accent, 0.25)}; }}
QProgressBar {{ background: {p.border}; border: none; border-radius: 3px; height: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}

/* ------------------------------------------------------------ app chrome */
#TitleBar {{ background: {p.chrome}; }}
#TitleBar QLabel {{ color: {p.chrome_text}; }}
#TitleBar QLabel#AppTitle {{ font-size: 18px; font-weight: 600; }}
#TitleBar QLabel#AppTagline {{ color: {p.chrome_muted}; font-size: 12px; }}
#TitleBar QLabel#StatusText {{ color: {p.chrome_text}; font-weight: 500; }}
#Sidebar {{ background: transparent; }}
#Sidebar QLabel {{ color: {p.chrome_text}; }}
QPushButton#NavButton {{ background: transparent; border: none; color: {p.chrome_text}; text-align: left;
    padding: 10px 14px; border-radius: 8px; font-size: 14px; font-weight: 500; }}
QPushButton#NavButton:hover {{ background: {p.chrome_hover}; }}
QPushButton#NavButton:checked {{ background: {p.accent}; color: #FFFFFF; font-weight: 600; }}
QComboBox#ChromeCombo {{ background: {p.chrome_button}; color: {p.chrome_text}; border: 1px solid {mix(p.chrome, '#FFFFFF', 0.12)}; }}
QComboBox#ChromeCombo::down-arrow {{ image: url({a['chev_chrome']}); }}
QComboBox#ChromeCombo QAbstractItemView {{ background: {p.chrome}; color: {p.chrome_text}; selection-background-color: {p.chrome_hover}; selection-color: {p.chrome_text}; border-color: {p.chrome_hover}; }}
"""
