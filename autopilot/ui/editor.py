"""One open workflow: canvas, floating toolbars and undo/redo history."""
from __future__ import annotations

import json
import time
from typing import List, Optional

from PyQt5.QtCore import QPointF, QTimer, pyqtSignal
from PyQt5.QtWidgets import QComboBox, QFrame, QMenu, QToolButton, QVBoxLayout, QWidget

from ..core.action import CATEGORY_ORDER, all_actions, get_action
from ..core.workflow import Workflow
from . import icons, theme
from .canvas import FlowScene, FlowView
from .widgets import divider, hbox, set_icon, shadow, tool_button

QUICK_ACTIONS = ["open_url", "find_widget", "type_text", "wait", "if", "retry", "discord", "monitor"]


def actions_menu(parent, callback, exclude=("start",)) -> QMenu:
    """Menu of every registered action grouped by category."""
    m = QMenu(parent)
    by_cat = {}
    for cls in all_actions():
        if cls.type_id in exclude:
            continue
        by_cat.setdefault(cls.category, []).append(cls)
    for cat in CATEGORY_ORDER + [c for c in by_cat if c not in CATEGORY_ORDER]:
        if cat not in by_cat:
            continue
        sec = m.addAction(cat.upper())
        sec.setEnabled(False)
        for cls in by_cat[cat]:
            a = m.addAction(icons.icon(cls.icon, cls.color, 18), cls.name)
            a.setToolTip(cls.description)
            a.triggered.connect(lambda _=False, t=cls.type_id: callback(t))
    return m


class _Floating(QFrame):
    def __init__(self, parent, vertical=True):
        super().__init__(parent)
        self.setObjectName("Floating")
        self.lay = QVBoxLayout(self) if vertical else None
        self.apply_theme()
        shadow(self, 18, 3, 26)

    def apply_theme(self):
        p = theme.palette()
        self.setStyleSheet(f"QFrame#Floating {{ background: {p.surface}; border: 1px solid {p.border};"
                           f" border-radius: 10px; }}")


class WorkflowEditor(QWidget):
    dirty_changed = pyqtSignal(bool)
    node_selected = pyqtSignal(object)
    changed = pyqtSignal(str)
    node_menu = pyqtSignal(str, object)
    edge_menu = pyqtSignal(str, object)
    rename_node = pyqtSignal(str)
    connect_empty = pyqtSignal(str, str, object, object)
    image_dropped = pyqtSignal(str, object)

    def __init__(self, workflow: Workflow, settings):
        super().__init__()
        self.workflow = workflow
        self.settings = settings
        self.dirty = False
        self.scene = FlowScene(workflow, settings)
        self.view = FlowView(self.scene)
        self.view.setParent(self)
        self._undo: List[str] = [self._snap()]
        self._redo: List[str] = []
        self._last_push = 0.0
        self._last_reason = ""

        self.scene.model_changed.connect(self._on_change)
        self.scene.node_selected.connect(self.node_selected)
        self.scene.node_menu_requested.connect(self.node_menu)
        self.scene.edge_menu_requested.connect(self.edge_menu)
        self.scene.node_rename_requested.connect(self.rename_node)
        self.scene.connect_to_empty.connect(self.connect_empty)
        self.view.image_dropped.connect(self.image_dropped)

        # --- left tool strip
        self.tools = _Floating(self)
        tl = self.tools.lay
        tl.setContentsMargins(5, 6, 5, 6)
        tl.setSpacing(2)
        self.t_select = tool_button("pointer", "Select (drag on empty canvas to box-select)", checkable=True,
                                    color="accent", slot=lambda: self._mode(False))
        self.t_pan = tool_button("move", "Pan (or hold Space / middle mouse)", checkable=True,
                                 slot=lambda: self._mode(True))
        self.t_select.setChecked(True)
        tl.addWidget(self.t_select)
        tl.addWidget(self.t_pan)
        tl.addWidget(divider())
        self.quick_buttons = []
        for t in QUICK_ACTIONS:
            cls = get_action(t)
            b = tool_button(cls.icon, f"Add “{cls.name}” after the selected step\n{cls.description}",
                            slot=lambda _=False, t=t: self.add_after_selected(t))
            tl.addWidget(b)
            self.quick_buttons.append(b)
        more = QToolButton()
        more.setProperty("variant", "tool")
        set_icon(more, "dots", "text_muted", 18)
        more.setToolTip("All actions")
        more.setPopupMode(QToolButton.InstantPopup)
        more.setMenu(actions_menu(more, self.add_after_selected))
        self._more = more
        tl.addWidget(more)
        tl.addWidget(divider())
        tl.addWidget(tool_button("layout", "Tidy up layout (Ctrl+L)", slot=self.auto_layout))
        self.b_undo = tool_button("undo", "Undo (Ctrl+Z)", slot=self.undo)
        self.b_redo = tool_button("redo", "Redo (Ctrl+Y)", slot=self.redo)
        tl.addWidget(self.b_undo)
        tl.addWidget(self.b_redo)
        for i in range(tl.count()):
            w = tl.itemAt(i).widget()
            if isinstance(w, QToolButton):
                w.setFixedSize(38, 38)

        # --- zoom box
        self.zoombox = _Floating(self, vertical=False)
        zl = hbox(spacing=2, margins=(4, 3, 4, 3))
        self.zoombox.setLayout(zl)
        zin = tool_button("zoom-in", "Zoom in", slot=lambda: self.view.set_zoom(self.view.zoom * 1.2, True))
        zout = tool_button("zoom-out", "Zoom out", slot=lambda: self.view.set_zoom(self.view.zoom / 1.2, True))
        fit = tool_button("fit", "Fit to view (Ctrl+0)", slot=self.view.fit_all)
        self.zoom_combo = QComboBox()
        self.zoom_combo.setEditable(False)
        for z in (50, 75, 100, 125, 150, 200):
            self.zoom_combo.addItem(f"{z}%", z)
        self.zoom_combo.setFixedWidth(96)
        self.zoom_combo.setStyleSheet("QComboBox { border: none; background: transparent; font-weight: 600; }")
        self.zoom_combo.activated.connect(lambda i: self.view.set_zoom(self.zoom_combo.itemData(i) / 100, True))
        self.view.zoom_changed.connect(self._zoom_label)
        zl.addWidget(zin)
        zl.addWidget(divider(vertical=True))
        zl.addWidget(zout)
        zl.addWidget(divider(vertical=True))
        zl.addWidget(self.zoom_combo)
        zl.addWidget(fit)
        self._zoom_label(100)
        self._update_undo_buttons()
        QTimer.singleShot(0, self._initial_view)

    def _initial_view(self):
        items = list(self.scene.items_by_id.values())
        if not items:
            return
        self.view.fit_all()
        if self.view.zoom > 1.0:
            self.view.set_zoom(1.0, True)
        if self.view.zoom < 0.8:
            self.view.set_zoom(0.8, True)
            r = items[0].sceneBoundingRect()
            for it in items[1:]:
                r = r.united(it.sceneBoundingRect())
            vh = self.view.viewport().height() / self.view.zoom
            # leave room for the floating zoom bar above the first node
            self.view.centerOn(QPointF(r.center().x(), r.top() - 84 / self.view.zoom + vh / 2))

    def apply_theme(self):
        self.tools.apply_theme()
        self.zoombox.apply_theme()
        stale = self._more.menu()           # rebuilt for the new icon colours; free the old one
        self._more.setMenu(actions_menu(self._more, self.add_after_selected))
        if stale is not None:
            stale.deleteLater()
        self.scene.update()
        self.view.viewport().update()

    def _fit_tools(self):
        """Hide quick-add buttons (still reachable via '…') when the canvas is short."""
        avail = self.height() - 24
        for b in self.quick_buttons:
            b.setVisible(True)
        self.tools.adjustSize()
        for b in reversed(self.quick_buttons):
            if self.tools.sizeHint().height() <= avail:
                break
            b.setVisible(False)
            self.tools.adjustSize()
        self.tools.adjustSize()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.view.setGeometry(self.rect())
        self._fit_tools()
        self.tools.move(12, 12)
        self.zoombox.adjustSize()
        self.zoombox.move(self.width() - self.zoombox.width() - 14, 12)
        self.tools.raise_()
        self.zoombox.raise_()

    def _zoom_label(self, pct):
        i = self.zoom_combo.findData(pct)
        if i < 0:
            self.zoom_combo.setItemText(self.zoom_combo.currentIndex(), f"{pct}%")
        else:
            for j, z in enumerate((50, 75, 100, 125, 150, 200)):
                self.zoom_combo.setItemText(j, f"{z}%")
            self.zoom_combo.setCurrentIndex(i)

    def _mode(self, pan: bool):
        self.t_select.setChecked(not pan)
        self.t_pan.setChecked(pan)
        set_icon(self.t_select, "pointer", "accent" if not pan else "text_muted", 18)
        set_icon(self.t_pan, "move", "accent" if pan else "text_muted", 18)
        self.view.set_pan_mode(pan)

    # ------------------------------------------------------------- editing
    def add_after_selected(self, type_id: str, params: dict = None) -> Optional[str]:
        sel = self.scene.selected_node_ids()
        after = sel[0] if len(sel) == 1 else None
        if after:
            cls = get_action(self.workflow.nodes[after].type)
            if not cls or not cls.outputs:      # End / Stop cannot be followed: insert before them
                inc = self.workflow.incoming(after)
                if inc:
                    nid = self.scene.add_node(type_id, after=inc[0].source, port=inc[0].port, params=params)
                    self._ensure_visible(nid)
                    return nid
                after = None
        if after is None:
            # append before the End node if the chain is simple
            end = next((n for n in self.workflow.nodes.values() if n.type == "end"), None)
            inc = self.workflow.incoming(end.id) if end else []
            if len(inc) == 1:
                nid = self.scene.add_node(type_id, after=inc[0].source, port=inc[0].port, params=params)
            else:
                c = self.view.mapToScene(self.view.viewport().rect().center())
                nid = self.scene.add_node(type_id, pos=c, params=params)
        else:
            nid = self.scene.add_node(type_id, after=after, params=params)
        self._ensure_visible(nid)
        return nid

    def _ensure_visible(self, nid):
        it = self.scene.items_by_id.get(nid)
        if it:
            self.view.ensureVisible(it, 80, 80)

    def auto_layout(self):
        self.scene.auto_layout()
        self.view.fit_all()
        if self.view.zoom > 1.0:
            self.view.set_zoom(1.0, True)

    def node_params_changed(self, node_id: str):
        self.scene.refresh_node(node_id)
        self._on_change("param")

    def _snap(self) -> str:
        return json.dumps(self.workflow.to_dict(), sort_keys=True)

    def _on_change(self, reason: str):
        snap = self._snap()
        now = time.time()
        if reason in ("param", "meta") and reason == self._last_reason and now - self._last_push < 1.0 and len(self._undo) > 1:
            self._undo[-1] = snap
        elif snap != self._undo[-1]:
            self._undo.append(snap)
            if len(self._undo) > 80:
                self._undo.pop(0)
        self._redo.clear()
        self._last_push, self._last_reason = now, reason
        self._update_undo_buttons()
        self.set_dirty(True)
        self.changed.emit(reason)

    def set_dirty(self, d: bool):
        if d != self.dirty:
            self.dirty = d
            self.dirty_changed.emit(d)

    def _restore(self, snap: str):
        wf = Workflow.from_dict(json.loads(snap))
        # keep identity object so other references stay valid
        self.workflow.nodes, self.workflow.edges = wf.nodes, wf.edges
        self.workflow.name, self.workflow.description = wf.name, wf.description
        self.workflow.group, self.workflow.enabled = wf.group, wf.enabled
        self.scene.rebuild()
        self._update_undo_buttons()
        self.set_dirty(True)
        self.changed.emit("undo")

    def undo(self):
        if len(self._undo) > 1:
            self._redo.append(self._undo.pop())
            self._last_reason = ""
            self._restore(self._undo[-1])

    def redo(self):
        if self._redo:
            s = self._redo.pop()
            self._undo.append(s)
            self._last_reason = ""
            self._restore(s)

    def _update_undo_buttons(self):
        self.b_undo.setEnabled(len(self._undo) > 1)
        self.b_redo.setEnabled(bool(self._redo))
