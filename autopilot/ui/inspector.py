"""Property inspector, generated from each action's Field schema."""
from __future__ import annotations

import copy
from typing import Dict, List, Optional

from PyQt5.QtCore import QSize, Qt, QTime, QTimer, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
                             QPushButton, QScrollArea, QSpinBox, QStackedWidget,
                             QTabBar, QTimeEdit, QToolButton, QVBoxLayout, QWidget)

from .. import compat
from ..core.action import TAB_ADVANCED, TAB_ERRORS, TAB_GENERAL, Field, get_action
from ..core.workflow import Workflow
from ..services import browser as br
from ..services import storage
from ..actions import conditions as cond
from . import capture, icons, theme
from .widgets import fill_combo
from .widgets import (DurationEdit, IconBadge, SliderField, ToggleSwitch, button, clear_layout, divider,
                      hbox, icon_label, label, set_icon, tool_button, vbox)


# ===================================================================== image
class ImageField(QWidget):
    """Reference image picker: preview + Change / Paste (Ctrl+V) / Capture."""
    changed = pyqtSignal(str)

    def __init__(self, value: str = "", compact: bool = False):
        super().__init__()
        self.value = value or ""
        self.compact = compact
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setObjectName("ImagePreview")
        side = 74 if compact else 116
        self.preview.setFixedSize(QSize(side + (40 if compact else 60), side))
        self.preview.setCursor(Qt.PointingHandCursor)
        self.preview.mousePressEvent = lambda e: self._browse()
        self.meta = label("", "Subtle")

        self.b_change = button("Change Image" if not compact else "", "image", tooltip="Choose an image file",
                               slot=self._browse)
        self.b_paste = button(f"Paste ({compat.MOD_LABEL}+V)" if not compact else "", "clipboard",
                              tooltip=f"Paste a screenshot from the clipboard ({compat.MOD_LABEL}+V)", slot=self.paste)
        self.b_capture = button("Capture Screen" if not compact else "", "camera",
                                tooltip="Select the widget directly on screen", slot=self._capture)
        self.b_crop = tool_button("crop", "Crop image", slot=self._crop)
        self.b_clear = tool_button("trash", "Remove image", slot=lambda: self.set_value("", emit=True))
        for b in (self.b_change, self.b_paste, self.b_capture):
            b.setMinimumHeight(36)
            if not compact:
                b.setStyleSheet("text-align: left; padding-left: 12px;")
        if compact:
            row = hbox(self.preview, vbox(hbox(self.b_change, self.b_paste, self.b_capture, None, spacing=6),
                                          hbox(self.meta, None, self.b_crop, self.b_clear, spacing=2), spacing=6),
                       spacing=10)
        else:
            right = vbox(self.b_change, self.b_paste, self.b_capture, spacing=8)
            row = vbox(hbox(self.preview, right, spacing=12), hbox(self.meta, None, self.b_crop, self.b_clear, spacing=2),
                       spacing=4)
        self.setLayout(row)
        self._narrow = False
        self._render()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.compact:
            return
        narrow = self.width() < 330
        if narrow != self._narrow:
            self._narrow = narrow
            side = 92 if narrow else 116
            self.preview.setFixedSize(QSize(side + (30 if narrow else 60), side))
            for b, t in ((self.b_change, "Change Image"), (self.b_paste, f"Paste ({compat.MOD_LABEL}+V)"),
                         (self.b_capture, "Capture Screen")):
                b.setText("" if narrow else t)
            self._render()

    def set_value(self, v: str, emit: bool = False):
        self.value = v or ""
        self._render()
        if emit:
            self.changed.emit(self.value)

    def _render(self):
        pal = theme.palette()
        self.preview.setStyleSheet(
            f"QLabel#ImagePreview {{ background: {pal.surface_alt}; border: 1px dashed {pal.border_strong};"
            f" border-radius: 9px; }}")
        p = storage.asset_path(self.value) if self.value else None
        if p and p.exists():
            pm = QPixmap(str(p))
            self.meta.setText(f"{pm.width()} × {pm.height()} px")
            box = self.preview.size() - QSize(14, 14)
            if pm.width() > box.width() or pm.height() > box.height():
                pm = pm.scaled(box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview.setPixmap(pm)
            self.preview.setToolTip(str(p))
            self.b_crop.setEnabled(True)
            self.b_clear.setEnabled(True)
        else:
            self.preview.setPixmap(icons.pixmap("upload-image", pal.text_subtle, 28))
            self.meta.setText(f"No image yet - paste with {compat.MOD_LABEL}+V" if not self.compact else "No image")
            self.preview.setToolTip("Click to choose an image")
            self.b_crop.setEnabled(False)
            self.b_clear.setEnabled(bool(self.value))

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose reference image", "",
                                           "Images (*.png *.jpg *.jpeg *.bmp)")
        if f:
            self.set_value(storage.import_asset_file(f), emit=True)

    def paste(self) -> bool:
        name = capture.clipboard_image_asset()
        if not name:
            QMessageBox.information(self, "Paste image",
                                    "The clipboard does not contain an image.\n\n"
                                    + ("Tip: press Cmd+Ctrl+Shift+4 to snip a part of the screen, then Cmd+V here."
                                     if compat.IS_MAC else
                                     "Tip: press Win+Shift+S to snip a part of the screen, then Ctrl+V here."))
            return False
        self.set_value(name, emit=True)
        return True

    def _capture(self):
        def done(img):
            if isinstance(img, QImage) and not img.isNull():
                self.set_value(capture.save_qimage_asset(img), emit=True)
        capture.start_capture(self.window(), "image", done)

    def _crop(self):
        p = storage.asset_path(self.value)
        if not p or not p.exists():
            return
        dlg = capture.CropDialog(QImage(str(p)), self)
        try:
            if dlg.exec_():
                self.set_value(capture.save_qimage_asset(dlg.result_image()), emit=True)
        finally:
            dlg.deleteLater()      # it holds a full-size copy of the image


# ==================================================================== region
class RegionField(QWidget):
    changed = pyqtSignal(object)

    def __init__(self, value=None, point: bool = False):
        super().__init__()
        self.point = point
        self.value = list(value) if value else None
        self.text = QLabel()
        self.text.setObjectName("Muted")
        pick = button("Pick" if point else "Select area", "crosshair", slot=self._pick)
        clear = tool_button("x", "Clear", slot=lambda: self._set(None))
        self.setLayout(hbox(self.text, None, pick, clear, spacing=6))
        self._render()

    def _render(self):
        v = self.value
        if not v:
            self.text.setText("Current mouse position" if self.point else "Entire screen")
        elif self.point:
            self.text.setText(f"X {v[0]},  Y {v[1]}")
        else:
            self.text.setText(f"{v[2]} × {v[3]} px  at ({v[0]}, {v[1]})")

    def _set(self, v):
        self.value = list(v) if v else None
        self._render()
        self.changed.emit(self.value)

    def _pick(self):
        capture.start_capture(self.window(), "point" if self.point else "region",
                              lambda r: self._set(r) if r else None)


# ============================================================ profile picker
class ProfileField(QWidget):
    changed = pyqtSignal(str)

    def __init__(self, value: str, browser: str):
        super().__init__()
        self.combo = QComboBox()
        self.combo.setEditable(False)
        self.browser = browser
        refresh = tool_button("refresh", "Reload profiles", slot=self.reload)
        self.setLayout(hbox(self.combo, refresh, spacing=6))
        self.reload(value)
        self.combo.currentIndexChanged.connect(lambda _: self.changed.emit(self.combo.currentData() or ""))

    def reload(self, value=None):
        value = self.combo.currentData() if value is None or value is False else value
        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem("Last used profile (browser default)", "")
        for d, name in br.list_profiles(self.browser):
            self.combo.addItem(f"{name}   ·   {d}", d)
        idx = self.combo.findData(value)
        if idx < 0 and value:
            self.combo.addItem(value, value)
            idx = self.combo.count() - 1
        self.combo.setCurrentIndex(max(0, idx))
        self.combo.blockSignals(False)


# ================================================================ conditions
DAY_SHORT = ["M", "T", "W", "T", "F", "S", "S"]


class ConditionRow(QFrame):
    changed = pyqtSignal()
    removed = pyqtSignal(object)

    def __init__(self, data: Dict):
        super().__init__()
        self.setObjectName("SoftCard")
        self.data = dict(cond.default_condition(data.get("type", "image_visible")), **data)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(10, 10, 10, 10)
        self.lay.setSpacing(8)
        self.build()

    def build(self):
        clear_layout(self.lay)
        d = self.data
        typ = QComboBox()
        for k, v in cond.CONDITION_TYPES:
            typ.addItem(v, k)
        typ.setCurrentIndex(max(0, typ.findData(d["type"])))
        typ.currentIndexChanged.connect(lambda _: self._type_changed(typ.currentData()))
        rm = tool_button("trash", "Remove condition", slot=lambda: self.removed.emit(self))
        self.lay.addLayout(hbox(typ, rm, spacing=6))
        t = d["type"]
        if t in ("image_visible", "image_not_visible"):
            img = ImageField(d.get("image", ""), compact=True)
            img.changed.connect(lambda v: self._set("image", v))
            conf = QSpinBox()
            conf.setRange(50, 100)
            conf.setSuffix(" % confidence")
            conf.setValue(int(d.get("confidence", 85)))
            conf.valueChanged.connect(lambda v: self._set("confidence", v))
            self.lay.addWidget(img)
            self.lay.addWidget(conf)
        elif t == "last_result":
            c = QComboBox()
            c.addItem("Succeeded", True)
            c.addItem("Failed", False)
            c.setCurrentIndex(0 if d.get("expect", True) else 1)
            c.currentIndexChanged.connect(lambda _: self._set("expect", c.currentData()))
            self.lay.addWidget(c)
        elif t == "variable":
            var = QLineEdit(d.get("var", ""))
            var.setPlaceholderText("variable name")
            op = QComboBox()
            for k, v in cond.OPERATORS:
                op.addItem(v, k)
            op.setCurrentIndex(max(0, op.findData(d.get("op", "=="))))
            val = QLineEdit(str(d.get("value", "")))
            val.setPlaceholderText("value")
            var.textChanged.connect(lambda v: self._set("var", v))
            op.currentIndexChanged.connect(lambda _: self._set("op", op.currentData()))
            val.textChanged.connect(lambda v: self._set("value", v))
            self.lay.addWidget(var)
            self.lay.addLayout(hbox(op, val, spacing=6))
        elif t == "time_between":
            a, b = QTimeEdit(), QTimeEdit()
            for w, key in ((a, "start"), (b, "end")):
                w.setDisplayFormat("HH:mm")
                hh, mm = (d.get(key, "00:00") + ":0").split(":")[:2]
                w.setTime(QTime(int(hh), int(mm)))
                w.timeChanged.connect(lambda tm, k=key: self._set(k, tm.toString("HH:mm")))
            self.lay.addLayout(hbox(a, label("and", "Muted"), b, spacing=8))
        elif t == "weekday":
            row = QHBoxLayout()
            row.setSpacing(4)
            for i, n in enumerate(DAY_SHORT):
                btn = QPushButton(n)
                btn.setCheckable(True)
                btn.setChecked(i in d.get("days", []))
                btn.setFixedSize(30, 30)
                btn.setProperty("variant", "")
                btn.toggled.connect(lambda on, i=i: self._toggle_day(i, on))
                btn.setStyleSheet(day_button_style())
                row.addWidget(btn)
            row.addStretch()
            self.lay.addLayout(row)

    def _toggle_day(self, i, on):
        days = set(self.data.get("days", []))
        days.add(i) if on else days.discard(i)
        self._set("days", sorted(days))

    def _type_changed(self, t):
        self.data["type"] = t
        QTimer.singleShot(0, self.build)
        self.changed.emit()

    def _set(self, k, v):
        self.data[k] = v
        self.changed.emit()


def day_button_style() -> str:
    p = theme.palette()
    return (f"QPushButton {{ padding: 0; border-radius: 15px; font-weight: 600; background: {p.surface};"
            f" border: 1px solid {p.border_strong}; color: {p.text_muted}; }}"
            f"QPushButton:checked {{ background: {p.accent}; border-color: {p.accent}; color: #FFFFFF; }}")


class ConditionsEditor(QWidget):
    changed = pyqtSignal(list)

    def __init__(self, value: List[Dict]):
        super().__init__()
        self.rows: List[ConditionRow] = []
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        add = button("Add condition", "plus", "ghost", slot=lambda: self._add(cond.default_condition("variable")))
        add.setStyleSheet("text-align: left;")
        self.setLayout(vbox(self.box, add, spacing=8))
        for c in value or []:
            self._add(c, emit=False)

    def _add(self, data, emit=True):
        r = ConditionRow(copy.deepcopy(data))
        r.changed.connect(self._emit)
        r.removed.connect(self._remove)
        self.rows.append(r)
        self.box.addWidget(r)
        if emit:
            self._emit()

    def _remove(self, row):
        self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self._emit()

    def _emit(self):
        self.changed.emit([copy.deepcopy(r.data) for r in self.rows])


# =============================================================== field rows
class FieldRow(QWidget):
    """Label + editor for one Field. Emits value_changed(key, value)."""
    value_changed = pyqtSignal(str, object)

    def __init__(self, f: Field, value, params: Dict, ctx: "Inspector"):
        super().__init__()
        self.f = f
        self.ctx = ctx
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(7)
        self.editor = self._make_editor(f, value, params)
        if f.kind == "bool":
            lab = QLabel(f.label)
            lab.setWordWrap(True)
            row = hbox(lab, None, self.editor, spacing=10)
            lay.addLayout(row)
        elif f.kind == "info":
            lay.addWidget(self.editor)
        else:
            head = QHBoxLayout()
            head.setSpacing(6)
            lab = label(f.label, "FieldLabel")
            head.addWidget(lab)
            if f.help:
                h = icon_label("info", "text_subtle", 15)
                h.setToolTip(f.help)
                head.addWidget(h)
            head.addStretch()
            lay.addLayout(head)
            lay.addWidget(self.editor)
        if f.help and f.kind in ("image", "region", "point", "multiline", "conditions"):
            pass

    def _emit(self, v):
        self.value_changed.emit(self.f.key, v)

    def _make_editor(self, f: Field, v, params):
        k = f.kind
        if k == "text":
            w = QLineEdit("" if v is None else str(v))
            w.setPlaceholderText(f.placeholder)
            w.textChanged.connect(self._emit)
            return w
        if k == "multiline":
            w = QPlainTextEdit("" if v is None else str(v))
            w.setPlaceholderText(f.placeholder)
            w.setFixedHeight(84)
            w.textChanged.connect(lambda: self._emit(w.toPlainText()))
            return w
        if k == "int":
            w = QSpinBox()
            w.setRange(int(f.minimum), int(f.maximum))
            w.setValue(int(v or 0))
            if f.suffix:
                w.setSuffix(f.suffix)
            w.valueChanged.connect(self._emit)
            return w
        if k == "float":
            w = QDoubleSpinBox()
            w.setRange(f.minimum, f.maximum)
            w.setDecimals(f.decimals)
            w.setSingleStep(f.step)
            w.setValue(float(v or 0))
            if f.suffix:
                w.setSuffix(f.suffix)
            w.valueChanged.connect(self._emit)
            return w
        if k == "duration":
            w = DurationEdit(float(v or 0), params.get(f"{f.key}__unit", ""))
            w.valueChanged.connect(self._emit)
            w.unit.currentIndexChanged.connect(
                lambda _: self.value_changed.emit(f"{f.key}__unit", w.unit.currentData()))
            return w
        if k == "bool":
            w = ToggleSwitch(bool(v))
            w.toggled.connect(self._emit)
            return w
        if k == "choice":
            w = QComboBox()
            fill_combo(w, f.options, f.disabled_options, v)
            if v in f.disabled_options:
                w.setToolTip(f.disabled_options[v] + " This step runs with PyAutoGUI here.")
            w.currentIndexChanged.connect(lambda _: self._emit(w.currentData()))
            return w
        if k == "slider":
            w = SliderField(int(v or 0), int(f.minimum), int(f.maximum), f.suffix or "")
            w.valueChanged.connect(self._emit)
            return w
        if k == "image":
            w = ImageField(v or "")
            w.changed.connect(self._emit)
            self.ctx.paste_targets.append(w)
            return w
        if k in ("region", "point"):
            w = RegionField(v, point=(k == "point"))
            w.changed.connect(self._emit)
            return w
        if k == "chrome_profile":
            w = ProfileField(v or "", params.get("browser", "chrome"))
            w.changed.connect(self._emit)
            return w
        if k == "workflow":
            w = QComboBox()
            w.addItem("— Select a workflow —", "")
            for wf in (self.ctx.repo.list() if self.ctx.repo else []):
                if self.ctx.workflow is not None and wf.id == self.ctx.workflow.id:
                    continue
                w.addItem(wf.name, wf.id)
            w.setCurrentIndex(max(0, w.findData(v)))
            w.currentIndexChanged.connect(lambda _: self._emit(w.currentData()))
            return w
        if k == "conditions":
            w = ConditionsEditor(v or [])
            w.changed.connect(self._emit)
            return w
        if k == "hotkey":
            e = QLineEdit(v or "")
            e.setPlaceholderText(f.placeholder or "e.g. ctrl+shift+t")
            e.textChanged.connect(self._emit)
            presets = QToolButton()
            presets.setProperty("variant", "tool")
            set_icon(presets, "keyboard", "text_muted", 18)
            presets.setToolTip("Common keys")
            presets.setPopupMode(QToolButton.InstantPopup)
            m = QMenu(presets)
            presets_list = (["enter", "tab", "esc", "space", "backspace", "cmd+a", "cmd+c", "cmd+v", "cmd+l",
                             "cmd+t", "cmd+w", "ctrl+tab", "cmd+tab", "cmd+q", "cmd+r", "up", "down"]
                            if compat.IS_MAC else
                            ["enter", "tab", "esc", "space", "backspace", "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+l",
                             "ctrl+t", "ctrl+w", "ctrl+tab", "alt+tab", "alt+f4", "win+d", "f5", "up", "down"])
            for key in presets_list:
                m.addAction(key, lambda key=key: e.setText(key))
            presets.setMenu(m)
            box = QWidget()
            box.setLayout(hbox(e, presets, spacing=6))
            return box
        if k == "webhook":
            e = QLineEdit(v or "")
            e.setPlaceholderText("https://discord.com/api/webhooks/…")
            e.textChanged.connect(self._emit)
            test = button("Test", "discord", tooltip="Send a test message",
                          slot=lambda: self.ctx.test_webhook(e.text()))
            box = QWidget()
            box.setLayout(hbox(e, test, spacing=6))
            return box
        if k in ("file", "folder"):
            e = QLineEdit(v or "")
            e.setPlaceholderText(f.placeholder)
            e.textChanged.connect(self._emit)

            def browse():
                if k == "folder":
                    r = QFileDialog.getExistingDirectory(self, f.label)
                else:
                    r, _ = QFileDialog.getOpenFileName(self, f.label)
                if r:
                    e.setText(r.replace("/", "\\"))
            b = tool_button("folder-open", "Browse", slot=browse)
            box = QWidget()
            box.setLayout(hbox(e, b, spacing=6))
            return box
        if k == "info":
            lab = QLabel(str(v if v else f.default))
            lab.setObjectName("InfoBox")
            lab.setWordWrap(True)
            return lab
        w = QLineEdit(str(v or ""))
        w.textChanged.connect(self._emit)
        return w


# ================================================================= inspector
class Inspector(QFrame):
    node_changed = pyqtSignal(str)                  # node id
    workflow_meta_changed = pyqtSignal()
    test_requested = pyqtSignal(str)
    close_requested = pyqtSignal()
    schedule_requested = pyqtSignal(str)
    run_requested = pyqtSignal()

    def __init__(self, repo=None, settings=None):
        super().__init__()
        self.setObjectName("Panel")
        self.repo = repo
        self.settings = settings or {}
        self.workflow: Optional[Workflow] = None
        self.node = None
        self.rows: List[FieldRow] = []
        self.paste_targets: List[ImageField] = []
        self.section_labels = []
        self.groups: List[str] = []

        self.badge = IconBadge("image", "#6D5BF5", 38, 10)
        self.title = QLineEdit()
        self.title.setObjectName("InspectorTitle")
        self.title.textEdited.connect(self._rename)
        self.subtitle = label("", "Subtle")
        close = tool_button("close", "Close panel", slot=self.close_requested.emit)
        head = QHBoxLayout()
        head.setContentsMargins(18, 16, 12, 8)
        head.setSpacing(12)
        head.addWidget(self.badge)
        head.addLayout(vbox(self.title, self.subtitle, spacing=0), 1)
        head.addWidget(close, 0, Qt.AlignTop)

        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        self.tabs.currentChanged.connect(self._tab_changed)
        tabrow = QHBoxLayout()
        tabrow.setContentsMargins(18, 0, 18, 0)
        tabrow.addWidget(self.tabs)
        tabrow.addStretch()

        self.stack = QStackedWidget()
        self.footer = QWidget()
        self.enabled_toggle = ToggleSwitch(True, small=True)
        self.enabled_toggle.toggled.connect(self._toggle_enabled)
        self.test_btn = button("Test action", "flask", "outline", slot=lambda: self.node and self.test_requested.emit(self.node.id))
        fl = QHBoxLayout(self.footer)
        fl.setContentsMargins(18, 10, 18, 14)
        fl.addWidget(self.enabled_toggle)
        fl.addWidget(label("Enabled", "Muted"))
        fl.addStretch()
        fl.addWidget(self.test_btn)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(head)
        root.addLayout(tabrow)
        root.addWidget(divider())
        root.addWidget(self.stack, 1)
        root.addWidget(divider())
        root.addWidget(self.footer)
        self.apply_theme()
        self.show_workflow(None)

    def apply_theme(self):
        p = theme.palette()
        self.title.setStyleSheet(
            f"QLineEdit#InspectorTitle {{ font-size: 18px; font-weight: 600; border: 1px solid transparent;"
            f" background: transparent; padding: 2px 4px; }}"
            f"QLineEdit#InspectorTitle:hover {{ border-color: {p.border}; }}"
            f"QLineEdit#InspectorTitle:focus {{ border-color: {p.accent}; background: {p.input_bg}; }}")

    # ---------------------------------------------------------- helpers
    def _scroll_page(self) -> (QScrollArea, QVBoxLayout):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(18, 16, 18, 18)
        lay.setSpacing(16)
        area.setWidget(inner)
        return area, lay

    def _clear(self):
        self.rows = []
        self.section_labels = []
        self.paste_targets = []
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.deleteLater()
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.tabs.blockSignals(False)

    def _tab_changed(self, i):
        self.stack.setCurrentIndex(i)

    # -------------------------------------------------------- workflow view
    def show_workflow(self, wf: Optional[Workflow], groups: List[str] = None):
        self.workflow = wf
        self.node = None
        if groups is not None:
            self.groups = groups
        self._clear()
        self.footer.setVisible(False)
        self.badge.set("workflow", theme.palette().accent)
        if wf is None:
            self.title.setText("No workflow open")
            self.title.setReadOnly(True)
            self.subtitle.setText("")
            page = QWidget()
            self.stack.addWidget(page)
            return
        self.title.setReadOnly(False)
        self.title.setText(wf.name)
        self.subtitle.setText("Workflow settings · select a step to edit it")
        self.tabs.addTab(TAB_GENERAL)
        area, lay = self._scroll_page()

        desc = QPlainTextEdit(wf.description)
        desc.setPlaceholderText("What does this automation do?")
        desc.setFixedHeight(90)
        desc.textChanged.connect(lambda: self._meta("description", desc.toPlainText()))
        grp = QComboBox()
        grp.setEditable(True)
        grp.addItem("")
        for g in self.groups:
            grp.addItem(g)
        grp.setCurrentText(wf.group)
        grp.currentTextChanged.connect(lambda t: self._meta("group", t.strip()))
        en = ToggleSwitch(wf.enabled, small=True)
        en.toggled.connect(lambda on: self._meta("enabled", on))

        lay.addWidget(label("Description", "FieldLabel"))
        lay.addWidget(desc)
        lay.addWidget(label("Group", "FieldLabel"))
        lay.addWidget(grp)
        lay.addLayout(hbox(QLabel("Enabled (scheduled runs allowed)"), None, en))
        lay.addWidget(divider())
        n_steps = sum(1 for n in wf.nodes.values() if n.type not in ("start", "end"))
        stats = QLabel(f"<b>{n_steps}</b> steps  ·  <b>{len(wf.edges)}</b> connections")
        stats.setObjectName("Muted")
        lay.addWidget(stats)
        run = button("Run workflow", "play", "primary", slot=self.run_requested.emit)
        sched = button("Schedule…", "calendar", slot=lambda: self.schedule_requested.emit(wf.id))
        lay.addLayout(hbox(run, sched, None))
        tips = QLabel("<b>Quick tips</b><br>• Select a step, then use the toolbar to add the next step after it."
                      "<br>• Drag from a step's bottom port to connect it."
                      f"<br>• Press <b>{compat.MOD_LABEL}+V</b> with a screenshot on the clipboard to create a Find Widget step."
                      "<br>• Wheel to zoom, middle-drag or Space+drag to pan.")
        tips.setObjectName("InfoBox")
        tips.setWordWrap(True)
        lay.addWidget(tips)
        lay.addStretch(1)
        self.stack.addWidget(area)

    def _meta(self, key, value):
        if self.workflow is not None:
            setattr(self.workflow, key, value)
            self.workflow_meta_changed.emit()

    # ------------------------------------------------------------ node view
    def show_node(self, wf: Workflow, node_id: str):
        node = wf.nodes.get(node_id)
        if node is None:
            self.show_workflow(wf)
            return
        keep_tab = self.tabs.currentIndex() if self.node is not None and self.node.type == node.type else 0
        self.workflow = wf
        self.node = node
        cls = get_action(node.type)
        self._clear()
        self.title.setReadOnly(False)
        self.title.setText(node.title or cls.name)
        self.subtitle.setText(cls.name + ("" if not cls.description else f"  ·  {cls.description}"))
        self.badge.set(cls.icon, cls.color)
        self.footer.setVisible(True)
        self.test_btn.setVisible(cls.testable)
        self.enabled_toggle.blockSignals(True)
        self.enabled_toggle.setChecked(node.enabled)
        self.enabled_toggle.blockSignals(False)
        self.enabled_toggle.setEnabled(node.type != "start")

        params = cls.with_defaults(node.params)
        node.params = params
        tabs: Dict[str, List[Field]] = {}
        for f in cls.all_fields():
            tabs.setdefault(f.tab, []).append(f)
        order = [t for t in (TAB_GENERAL, TAB_ADVANCED, TAB_ERRORS) if t in tabs] + \
                [t for t in tabs if t not in (TAB_GENERAL, TAB_ADVANCED, TAB_ERRORS)]
        if not order:
            order = [TAB_GENERAL]
            tabs[TAB_GENERAL] = []
        for tab in order:
            self.tabs.addTab(tab)
            area, lay = self._scroll_page()
            section = None
            for f in tabs[tab]:
                if f.section and f.section != section and tab != TAB_GENERAL:
                    section = f.section
                    sl = label(section.upper(), "SectionTitle")
                    lay.addWidget(sl)
                    self.section_labels.append((sl, tab, section))
                row = FieldRow(f, params.get(f.key, f.default), params, self)
                row.value_changed.connect(self._value_changed)
                lay.addWidget(row)
                self.rows.append(row)
            if not tabs[tab]:
                lay.addWidget(label("This step has no settings.", "Muted"))
            lay.addStretch(1)
            self.stack.addWidget(area)
        self.tabs.setCurrentIndex(min(keep_tab, self.tabs.count() - 1))
        self.stack.setCurrentIndex(self.tabs.currentIndex())
        self._update_visibility()

    def _value_changed(self, key, value):
        if self.node is None:
            return
        self.node.params[key] = value
        if key == "browser":
            for r in self.rows:
                if r.f.kind == "chrome_profile":
                    r.editor.browser = value
                    r.editor.reload("")
                    self.node.params[r.f.key] = ""
        if key == "image" and self.node.type == "find_widget" and not self.node.params.get("label"):
            pass
        self._update_visibility()
        self.node_changed.emit(self.node.id)

    def _update_visibility(self):
        if self.node is None:
            return
        for r in self.rows:
            r.setVisible(r.f.is_visible(self.node.params))
        for lab, tab, section in self.section_labels:
            lab.setVisible(any(r.f.tab == tab and r.f.section == section and r.f.is_visible(self.node.params)
                               for r in self.rows))

    def _rename(self, text):
        if self.node is not None:
            self.node.title = text
            self.node_changed.emit(self.node.id)
        elif self.workflow is not None:
            self.workflow.name = text
            self.workflow_meta_changed.emit()

    def _toggle_enabled(self, on):
        if self.node is not None:
            self.node.enabled = on
            self.node_changed.emit(self.node.id)

    # ---------------------------------------------------------------- paste
    def paste_image(self) -> bool:
        """Paste into the visible image field of the current step, if any."""
        for w in self.paste_targets:
            try:
                if w.isVisible():
                    return w.paste()
            except RuntimeError:
                continue
        return False

    def has_paste_target(self) -> bool:
        return any(self._alive_visible(w) for w in self.paste_targets)

    @staticmethod
    def _alive_visible(w) -> bool:
        try:
            return w.isVisible()
        except RuntimeError:
            return False

    def test_webhook(self, url: str):
        from ..services import discord
        url = url.strip() or self.settings.get("discord_webhook", "")
        if not url:
            QMessageBox.warning(self, "Discord", "Enter a webhook URL here or set a default one in Settings.")
            return
        try:
            discord.send(url, "✅ AutoPilot Pro test message - your webhook works!",
                         username=self.settings.get("discord_username") or None)
            QMessageBox.information(self, "Discord", "Test message sent.")
        except Exception as e:
            QMessageBox.critical(self, "Discord", f"Could not send the message:\n{e}")
