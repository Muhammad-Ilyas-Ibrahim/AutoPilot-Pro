"""'My Automations' panel: grouped, searchable workflow list."""
from __future__ import annotations

from typing import Dict, List, Optional

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu,
                             QVBoxLayout, QWidget)

from ..core.action import get_action
from ..core.workflow import Workflow
from . import icons, theme
from .widgets import (IconBadge, SearchBox, ToggleSwitch, button, hbox, icon_label, label, tool_button)


def workflow_visual(wf: Workflow):
    """Pick an icon/colour that reflects what the workflow mostly does."""
    priority = ["monitor", "open_url", "find_widget", "discord", "type_text", "screenshot", "run_program"]
    types = {n.type for n in wf.nodes.values()}
    for t in priority:
        if t in types:
            cls = get_action(t)
            return cls.icon, cls.color
    return "workflow", theme.palette().accent


class _Elided(QLabel):
    def __init__(self, text):
        super().__init__(text)
        self._full = text
        self.setMinimumWidth(40)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width()))


class _Row(QWidget):
    toggled = pyqtSignal(str, bool)

    def __init__(self, wf: Workflow, running: bool = False):
        super().__init__()
        self.wf_id = wf.id
        name, color = workflow_visual(wf)
        self.badge = IconBadge(name, color, 24, 7)
        self.name = _Elided(wf.name)
        self.name.setObjectName("RowName")
        self.setToolTip(wf.description or wf.name)
        self.toggle = ToggleSwitch(wf.enabled, small=True)
        self.toggle.setProperty("tone", "success")
        self.toggle.setToolTip("Enabled - scheduled runs allowed")
        self.toggle.toggled.connect(lambda on: self.toggled.emit(self.wf_id, on))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(10)
        lay.addWidget(self.badge)
        lay.addWidget(self.name, 1)
        if running:
            r = icon_label("play-circle", "accent", 16)
            r.setToolTip("Running")
            lay.addWidget(r)
        lay.addWidget(self.toggle)


class WorkflowList(QFrame):
    open_requested = pyqtSignal(str)
    run_requested = pyqtSignal(str)
    rename_requested = pyqtSignal(str)
    duplicate_requested = pyqtSignal(str)
    delete_requested = pyqtSignal(str)
    export_requested = pyqtSignal(str)
    schedule_requested = pyqtSignal(str)
    toggled = pyqtSignal(str, bool)
    group_changed = pyqtSignal(str, str)
    new_group_requested = pyqtSignal()
    import_requested = pyqtSignal()
    new_requested = pyqtSignal()
    group_renamed = pyqtSignal(str, str)
    group_deleted = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("Panel")
        self.setMinimumWidth(240)
        self.workflows: List[Workflow] = []
        self.groups: List[str] = []
        self.collapsed: set = set()
        self.current: Optional[str] = None
        self.running_id: Optional[str] = None

        title = label("My Automations", "H2")
        self.search = SearchBox("Search workflows…")
        self.search.textChanged.connect(self.refresh)
        self.list = QListWidget()
        self.list.setSpacing(1)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.itemClicked.connect(self._clicked)
        self.list.itemDoubleClicked.connect(self._double)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        new_group = button("New Group", "plus", slot=self.new_group_requested.emit)
        more = tool_button("dots", "More", variant="", color="text_muted")
        more.setPopupMode(more.InstantPopup)
        m = QMenu(more)
        m.addAction(icons.icon("plus", theme.palette().text_muted), "New workflow", self.new_requested.emit)
        m.addAction(icons.icon("import", theme.palette().text_muted), "Import workflow…", self.import_requested.emit)
        m.addSeparator()
        m.addAction("Expand all groups", lambda: (self.collapsed.clear(), self.refresh()))
        m.addAction("Collapse all groups", lambda: (self.collapsed.update(self.groups + [""]), self.refresh()))
        more.setMenu(m)
        more.setMinimumSize(40, 36)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 14, 12, 12)
        lay.setSpacing(12)
        lay.addWidget(title)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        lay.addLayout(hbox(new_group, more, spacing=8))
        new_group.setMinimumHeight(36)
        new_group.setSizePolicy(new_group.sizePolicy().Expanding, new_group.sizePolicy().Fixed)
        self.apply_theme()

    def apply_theme(self):
        p = theme.palette()
        self.list.setStyleSheet(
            f"QListWidget {{ background: transparent; }}"
            f"QListWidget::item {{ border-radius: 8px; margin: 1px 0; }}"
            f"QListWidget::item:selected {{ background: {p.accent_soft}; border: 1px solid {theme.mix(p.accent, p.surface, 0.55)}; }}"
            f"QListWidget::item:hover:!selected {{ background: {p.surface_hover}; }}"
            f"QLabel#RowName {{ font-size: 14px; }}"
            f"QLabel#GroupName {{ color: {p.text_subtle}; font-size: 11px; font-weight: 700; letter-spacing: 0.6px; }}")
        self.refresh()

    def set_data(self, workflows: List[Workflow], groups: List[str]):
        self.workflows = workflows
        self.groups = list(groups)
        for wf in workflows:
            if wf.group and wf.group not in self.groups:
                self.groups.append(wf.group)
        self.refresh()

    def set_current(self, wf_id: Optional[str]):
        self.current = wf_id
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole) == wf_id:
                self.list.setCurrentItem(it)
                return
        self.list.clearSelection()

    def set_running(self, wf_id: Optional[str]):
        self.running_id = wf_id
        self.refresh()

    def refresh(self, *_):
        q = self.search.text().strip().lower()
        self.list.clear()
        groups: Dict[str, List[Workflow]] = {"": []}
        for g in self.groups:
            groups.setdefault(g, [])
        for wf in self.workflows:
            if q and q not in wf.name.lower() and q not in wf.description.lower():
                continue
            groups.setdefault(wf.group or "", []).append(wf)
        for g in [""] + sorted(k for k in groups if k):
            items = sorted(groups[g], key=lambda w: w.name.lower())
            if g:
                if q and not items:
                    continue
                self._add_header(g, len(items))
                if g in self.collapsed:
                    continue
            for wf in items:
                it = QListWidgetItem()
                it.setData(Qt.UserRole, wf.id)
                it.setSizeHint(QSize(100, 42))
                self.list.addItem(it)
                row = _Row(wf, running=(wf.id == self.running_id))
                row.toggled.connect(self.toggled)
                self.list.setItemWidget(it, row)
                if wf.id == self.current:
                    it.setSelected(True)
        if not self.workflows:
            it = QListWidgetItem()
            it.setFlags(Qt.NoItemFlags)
            it.setSizeHint(QSize(100, 70))
            self.list.addItem(it)
            lab = label("No workflows yet.\nClick “New Workflow” to start.", "Muted", wrap=True)
            lab.setAlignment(Qt.AlignCenter)
            self.list.setItemWidget(it, lab)

    def _add_header(self, g: str, count: int):
        it = QListWidgetItem()
        it.setData(Qt.UserRole, None)
        it.setData(Qt.UserRole + 1, g)
        it.setFlags(Qt.ItemIsEnabled)
        it.setSizeHint(QSize(100, 32))
        self.list.addItem(it)
        w = QWidget()
        chev = icon_label("chevron-right" if g in self.collapsed else "chevron-down", "text_subtle", 14)
        name = QLabel(g.upper())
        name.setObjectName("GroupName")
        cnt = label(str(count), "Subtle")
        lay = hbox(chev, name, None, cnt, spacing=6, margins=(6, 8, 10, 0))
        w.setLayout(lay)
        self.list.setItemWidget(it, w)

    def _clicked(self, it: QListWidgetItem):
        wf_id = it.data(Qt.UserRole)
        g = it.data(Qt.UserRole + 1)
        if wf_id:
            self.open_requested.emit(wf_id)
        elif g:
            self.collapsed.symmetric_difference_update({g})
            self.refresh()

    def _double(self, it):
        wf_id = it.data(Qt.UserRole)
        if wf_id:
            self.rename_requested.emit(wf_id)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        p = theme.palette()
        m = QMenu(self)
        wf_id = it.data(Qt.UserRole)
        g = it.data(Qt.UserRole + 1)
        if g and not wf_id:
            m.addAction(icons.icon("edit", p.text_muted), "Rename group…", lambda: self.group_renamed.emit(g, ""))
            m.addAction(icons.icon("trash", p.danger), "Delete group (keep workflows)", lambda: self.group_deleted.emit(g))
            m.exec_(self.list.viewport().mapToGlobal(pos))
            m.deleteLater()
            return
        if not wf_id:
            return
        m.addAction(icons.icon("play", p.accent), "Run", lambda: self.run_requested.emit(wf_id))
        m.addAction(icons.icon("folder-open", p.text_muted), "Open", lambda: self.open_requested.emit(wf_id))
        m.addAction(icons.icon("calendar", p.text_muted), "Schedule…", lambda: self.schedule_requested.emit(wf_id))
        m.addSeparator()
        m.addAction(icons.icon("edit", p.text_muted), "Rename…", lambda: self.rename_requested.emit(wf_id))
        m.addAction(icons.icon("copy", p.text_muted), "Duplicate", lambda: self.duplicate_requested.emit(wf_id))
        m.addAction(icons.icon("export", p.text_muted), "Export…", lambda: self.export_requested.emit(wf_id))
        gm = m.addMenu(icons.icon("layers", p.text_muted), "Move to group")
        gm.addAction("(No group)", lambda: self.group_changed.emit(wf_id, ""))
        for grp in self.groups:
            gm.addAction(grp, lambda grp=grp: self.group_changed.emit(wf_id, grp))
        m.addSeparator()
        m.addAction(icons.icon("trash", p.danger), "Delete…", lambda: self.delete_requested.emit(wf_id))
        m.exec_(self.list.viewport().mapToGlobal(pos))
        m.deleteLater()
