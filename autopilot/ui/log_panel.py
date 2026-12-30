"""Execution log view and the bottom run panel."""
from __future__ import annotations

import datetime as dt
from typing import Dict, List, Optional

from PyQt5.QtCore import QAbstractListModel, QModelIndex, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import (QAbstractItemView, QApplication, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QListView, QMenu, QStackedWidget, QStyle, QStyledItemDelegate,
                             QTabBar, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..services import scheduler as sched
from . import icons, theme
from .widgets import (StatusPill, ToggleSwitch, button, divider, hbox, icon_label, label, set_icon,
                      tool_button, vbox)

LEVEL_STYLE = {
    "start": ("play", "accent"),
    "success": ("check-circle", "success"),
    "error": ("x-circle", "danger"),
    "warning": ("alert", "warning"),
    "retry": ("refresh", "accent"),
    "info": ("info-circle", "accent"),
    "debug": ("dots", "text_subtle"),
}


class LogModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.entries: List[Dict] = []
        self.show_debug = False
        self._all: List[Dict] = []

    def rowCount(self, parent=QModelIndex()):  # noqa: B008  (Qt override signature)
        return len(self.entries)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        e = self.entries[index.row()]
        if role == Qt.DisplayRole:
            return e["msg"]
        if role == Qt.UserRole:
            return e
        if role == Qt.ToolTipRole:
            return e["msg"] if len(e["msg"]) > 80 else None
        return None

    def _visible(self, e):
        return self.show_debug or e.get("level") != "debug"

    def set_entries(self, entries: List[Dict]):
        self.beginResetModel()
        self._all = list(entries)
        self.entries = [e for e in self._all if self._visible(e)]
        self.endResetModel()

    def append(self, e: Dict):
        self._all.append(e)
        if len(self._all) > 4000:
            self.set_entries(self._all[-3000:])
            return
        if self._visible(e):
            n = len(self.entries)
            self.beginInsertRows(QModelIndex(), n, n)
            self.entries.append(e)
            self.endInsertRows()

    def set_debug(self, on: bool):
        self.show_debug = on
        self.set_entries(self._all)

    def clear(self):
        self.set_entries([])

    def text(self) -> str:
        return "\n".join(f"{dt.datetime.fromtimestamp(e['t']):%H:%M:%S}  [{e['level']}]  {e['msg']}" for e in self._all)


class LogDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        e = index.data(Qt.UserRole)
        lines = min(6, e["msg"].count("\n") + 1) if e else 1
        return QSize(100, 22 + 18 * lines)

    def paint(self, p: QPainter, option, index):
        e = index.data(Qt.UserRole)
        pal = theme.palette()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(option.rect)
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(pal.accent_soft))
        elif option.state & QStyle.State_MouseOver:
            p.fillRect(r, QColor(pal.surface_hover))
        f = theme.font(13)
        p.setFont(f)
        p.setPen(QColor(pal.text_muted))
        t = dt.datetime.fromtimestamp(e["t"]).strftime("%H:%M:%S")
        p.drawText(QRectF(r.left() + 14, r.top() + 4, 70, 22), Qt.AlignLeft | Qt.AlignVCenter, t)
        name, col = LEVEL_STYLE.get(e["level"], LEVEL_STYLE["info"])
        icons.render(p, name, QRectF(r.left() + 92, r.top() + 6, 17, 17), getattr(pal, col))
        p.setPen(QColor(pal.text if e["level"] != "debug" else pal.text_subtle))
        if e["level"] == "error":
            p.setPen(QColor(theme.mix(pal.danger, pal.text, 0.25)))
        msg = e["msg"]
        if msg.count("\n") > 5:
            msg = "\n".join(msg.split("\n")[:6]) + " …"
        p.drawText(QRectF(r.left() + 124, r.top() + 4, r.width() - 134, r.height() - 6),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, msg)
        p.restore()


class LogView(QListView):
    def __init__(self):
        super().__init__()
        self.model_ = LogModel()
        self.setModel(self.model_)
        self.setItemDelegate(LogDelegate(self))
        self.setUniformItemSizes(False)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.follow = True

    def append(self, e):
        sb = self.verticalScrollBar()
        at_end = sb.value() >= sb.maximum() - 4
        self.model_.append(e)
        if self.follow and at_end:
            self.scrollToBottom()

    def set_entries(self, entries):
        self.model_.set_entries(entries)
        self.scrollToBottom()

    def _menu(self, pos):
        m = QMenu(self)
        m.addAction(icons.icon("copy", theme.palette().text_muted), "Copy selected",
                    lambda: QApplication.clipboard().setText(
                        "\n".join(i.data(Qt.UserRole)["msg"] for i in self.selectedIndexes())))
        m.addAction("Copy entire log", lambda: QApplication.clipboard().setText(self.model_.text()))
        m.exec_(self.viewport().mapToGlobal(pos))
        m.deleteLater()


def fmt_duration(sec: float) -> str:
    sec = float(sec or 0)
    if sec < 60:
        return f"{sec:.1f}s"
    m, s = divmod(int(sec), 60)
    if m < 60:
        return f"{m}m {s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m"


STATUS_TONE = {"Completed": ("Completed Successfully", "success", "check-circle"),
               "Failed": ("Failed", "danger", "x-circle"),
               "Stopped": ("Stopped", "warning", "stop-circle"),
               "Running": ("Running…", "info", "play-circle"),
               "Paused": ("Paused", "warning", "pause"),
               "Ready": ("Ready", "neutral", "info-circle"),
               "Queued": ("Queued", "neutral", "clock")}


class SummaryCard(QWidget):
    run_again = pyqtSignal()
    details = pyqtSignal()
    pause_toggle = pyqtSignal()
    stop = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFixedWidth(410)
        self.compact = False
        self.pill = StatusPill("Ready", "neutral", "info-circle")
        self.l_dur = QLabel("Duration: –")
        self.l_act = QLabel("Actions: –")
        self.l_err = QLabel("No errors")
        for lab in (self.l_dur, self.l_act, self.l_err):
            lab.setMinimumWidth(190)
        self.i_dur = icon_label("clock", "text_muted", 17)
        self.i_act = icon_label("check-circle", "success", 17)
        self.i_err = icon_label("info-circle", "accent", 17)
        stats = vbox(self.pill, 6,
                     hbox(self.i_dur, self.l_dur, None, spacing=8),
                     hbox(self.i_act, self.l_act, None, spacing=8),
                     hbox(self.i_err, self.l_err, None, spacing=8), None, spacing=6)
        self.b_details = button("View Details", "chevron-down", "outline", slot=self.details.emit)
        self.b_again = button("Run Again", "play", "primary", slot=self.run_again.emit)
        self.b_pause = button("Pause", "pause", "outline", slot=self.pause_toggle.emit)
        self.b_stop = button("Stop", "stop", "danger", slot=self.stop.emit)
        for b in (self.b_details, self.b_again, self.b_pause, self.b_stop):
            b.setMinimumHeight(44)
            b.setMinimumWidth(156)
        right = vbox(self.b_details, self.b_again, self.b_pause, self.b_stop, None, spacing=10)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 16, 12)
        lay.setSpacing(14)
        lay.addLayout(stats, 1)
        lay.addLayout(right)
        self.set_running(False)

    def set_compact(self, on: bool) -> None:
        if on == self.compact:
            return
        self.compact = on
        self.setFixedWidth(318 if on else 410)
        for lab in (self.l_dur, self.l_act, self.l_err):
            lab.setMinimumWidth(130 if on else 190)
        for b in (self.b_details, self.b_again, self.b_pause, self.b_stop):
            b.setMinimumWidth(118 if on else 156)
            b.setMinimumHeight(38 if on else 44)
        self.b_details.setText("Details" if on else "View Details")

    def set_running(self, running: bool, paused: bool = False):
        for b in (self.b_details, self.b_again):
            b.setVisible(not running)
        for b in (self.b_pause, self.b_stop):
            b.setVisible(running)
        self.b_pause.setText("Resume" if paused else "Pause")
        set_icon(self.b_pause, "play" if paused else "pause", "accent", 16)

    def set_status(self, status: str):
        text, tone, ic = STATUS_TONE.get(status, (status, "neutral", "info-circle"))
        self.pill.set(text, tone, ic)

    def set_summary(self, duration: Optional[float], actions: Optional[int], errors: Optional[int], retries: int = 0):
        self.l_dur.setText(f"Duration: {fmt_duration(duration)}" if duration is not None else "Duration: –")
        self.l_act.setText(f"Actions: {actions}" + (f"  ·  Retries: {retries}" if retries else "")
                           if actions is not None else "Actions: –")
        if errors:
            self.l_err.setText(f"{errors} error{'s' if errors != 1 else ''}")
            set_icon(self.i_err, "x-circle", "danger", 17)
        else:
            self.l_err.setText("No errors")
            set_icon(self.i_err, "info-circle", "accent", 17)


class BottomPanel(QFrame):
    run_again = pyqtSignal()
    view_details = pyqtSignal(str)        # run id
    pause_toggle = pyqtSignal()
    stop = pyqtSignal()
    add_schedule = pyqtSignal()
    edit_schedule = pyqtSignal(str)
    toggle_schedule = pyqtSignal(str, bool)

    def __init__(self, history, schedules):
        super().__init__()
        self.setObjectName("Panel")
        self.history, self.schedules = history, schedules
        self.workflow_id: Optional[str] = None
        self.last_run_id: Optional[str] = None

        self.tabs = QTabBar()
        self.tabs.setObjectName("BottomTabs")
        self.tabs.setDrawBase(False)
        for t in ("Execution Log", "History", "Scheduler"):
            self.tabs.addTab(t)
        self.tabs.currentChanged.connect(self._tab)
        self.debug_toggle = ToggleSwitch(False, small=True)
        self.debug_toggle.setToolTip("Show detailed debug messages")
        self.debug_toggle.toggled.connect(lambda on: self.log.model_.set_debug(on))
        self.clear_btn = tool_button("trash", "Clear log", slot=lambda: self.log.model_.clear())
        self.collapse_btn = tool_button("chevron-down", "Collapse panel", slot=self._collapse)
        head = QHBoxLayout()
        head.setContentsMargins(16, 0, 10, 0)
        head.addWidget(self.tabs)
        head.addStretch()
        self.debug_lbl = label("Debug", "Subtle")
        head.addWidget(self.debug_lbl)
        head.addWidget(self.debug_toggle)
        head.addSpacing(6)
        head.addWidget(self.clear_btn)
        head.addWidget(self.collapse_btn)

        self.log = LogView()
        self.hist = QTableWidget(0, 6)
        self.hist.setHorizontalHeaderLabels(["Started", "Trigger", "Status", "Duration", "Actions", "Errors"])
        self._setup_table(self.hist)
        self.hist.cellDoubleClicked.connect(self._open_history)
        self.sched = QTableWidget(0, 4)
        self.sched.setHorizontalHeaderLabels(["Enabled", "Schedule", "Next run", "Last run"])
        self._setup_table(self.sched)
        self.sched.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.sched.setColumnWidth(0, 72)
        self.sched.cellDoubleClicked.connect(lambda r, c: self.edit_schedule.emit(self.sched.item(r, 1).data(Qt.UserRole)))
        add = button("Add schedule", "plus", "ghost", slot=self.add_schedule.emit)
        sched_page = QWidget()
        sched_page.setLayout(vbox(self.sched, hbox(add, None, label("Double-click a schedule to edit it", "Subtle")),
                                  spacing=4, margins=(0, 0, 8, 6)))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.log)
        self.stack.addWidget(self.hist)
        self.stack.addWidget(sched_page)

        self.card = SummaryCard()
        self.card.run_again.connect(self.run_again)
        self.card.details.connect(lambda: self.view_details.emit(self.last_run_id or ""))
        self.card.pause_toggle.connect(self.pause_toggle)
        self.card.stop.connect(self.stop)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.stack, 1)
        body.addWidget(divider(vertical=True))
        body.addWidget(self.card)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 4, 0, 0)
        root.setSpacing(0)
        root.addLayout(head)
        root.addWidget(divider())
        self.body = QWidget()
        self.body.setLayout(body)
        root.addWidget(self.body, 1)
        self.collapsed = False

    def _setup_table(self, t: QTableWidget):
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setShowGrid(False)
        t.horizontalHeader().setStretchLastSection(True)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setHighlightSections(False)
        t.setFrameShape(QFrame.NoFrame)

    def _collapse(self):
        self.collapsed = not self.collapsed
        self.body.setVisible(not self.collapsed)
        set_icon(self.collapse_btn, "chevron-up" if self.collapsed else "chevron-down", "text_muted", 18)
        self.setMaximumHeight(46 if self.collapsed else 16777215)

    def _tab(self, i):
        self.stack.setCurrentIndex(i)
        for w in (self.debug_toggle, self.clear_btn, self.debug_lbl):
            w.setVisible(i == 0)
        if i == 1:
            self.refresh_history()
        elif i == 2:
            self.refresh_schedules()

    def set_workflow(self, wf_id: Optional[str]):
        self.workflow_id = wf_id
        if self.stack.currentIndex() == 1:
            self.refresh_history()
        elif self.stack.currentIndex() == 2:
            self.refresh_schedules()

    def refresh_history(self):
        runs = self.history.list(self.workflow_id, limit=200) if self.workflow_id else []
        self.hist.setRowCount(len(runs))
        pal = theme.palette()
        for r, run in enumerate(runs):
            st = run.get("status", "")
            vals = [dt.datetime.fromtimestamp(run["started"]).strftime("%Y-%m-%d  %H:%M:%S"),
                    run.get("trigger", ""), st, fmt_duration(run.get("duration", 0)),
                    str(run.get("actions", 0)), str(run.get("errors", 0))]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setData(Qt.UserRole, run.get("run_id"))
                if c == 2:
                    col = {"Completed": pal.success, "Failed": pal.danger, "Stopped": pal.warning}.get(st, pal.text)
                    it.setForeground(QColor(col))
                    name = STATUS_TONE.get(st, ("", "", "info-circle"))[2]
                    it.setIcon(icons.icon(name, col, 16))
                self.hist.setItem(r, c, it)

    def _open_history(self, row, col):
        rid = self.hist.item(row, 0).data(Qt.UserRole)
        for run in self.history.list(self.workflow_id, limit=200):
            if run.get("run_id") == rid:
                self.show_run(run)
                self.tabs.setCurrentIndex(0)
                break

    def show_run(self, run: Dict):
        self.last_run_id = run.get("run_id")
        self.log.set_entries(run.get("logs", []))
        self.card.set_status(run.get("status", "Ready"))
        self.card.set_summary(run.get("duration"), run.get("actions"), run.get("errors"), run.get("retries", 0))

    def refresh_schedules(self):
        items = self.schedules.for_workflow(self.workflow_id) if self.workflow_id else []
        self.sched.setRowCount(len(items))
        for r, s in enumerate(items):
            tog = ToggleSwitch(s.enabled, small=True)
            tog.toggled.connect(lambda on, sid=s.id: self.toggle_schedule.emit(sid, on))
            holder = QWidget()
            holder.setLayout(hbox(tog, None, margins=(8, 0, 0, 0)))
            self.sched.setCellWidget(r, 0, holder)
            d = QTableWidgetItem((s.name + " - " if s.name else "") + sched.describe(s))
            d.setData(Qt.UserRole, s.id)
            self.sched.setItem(r, 1, d)
            nr = sched.next_run(s)
            self.sched.setItem(r, 2, QTableWidgetItem(
                "At next login" if s.kind == "startup" and s.enabled else (nr.strftime("%a %d %b, %H:%M") if nr else "–")))
            self.sched.setItem(r, 3, QTableWidgetItem(
                dt.datetime.fromtimestamp(s.last_run).strftime("%d %b %H:%M") + (f" · {s.last_status}" if s.last_status else "")
                if s.last_run else "Never"))
            self.sched.setRowHeight(r, 40)
