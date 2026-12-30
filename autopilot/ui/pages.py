"""Schedules, Execution Logs, Settings and About pages + the schedule editor."""
from __future__ import annotations

import copy
import datetime as dt
from typing import List, Optional

from PyQt5.QtCore import QDate, QRectF, Qt, QTime, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QPainter, QPen
from PyQt5.QtWidgets import (QAbstractButton, QAbstractItemView, QButtonGroup, QComboBox, QDateEdit,
                             QDialog, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                             QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                             QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTimeEdit, QVBoxLayout,
                             QWidget)

from .. import APP_NAME, APP_TAGLINE, __version__, compat, paths
from ..services import browser as br
from ..services import input_control as ic
from ..services import scheduler as sched
from . import icons, theme
from .inspector import day_button_style
from .log_panel import STATUS_TONE, LogView, fmt_duration
from .widgets import fill_combo
from .widgets import (EmptyState, fit_to_screen, IconBadge, StatusPill, ToggleSwitch, button, divider, hbox, label, set_icon, tool_button, vbox)

# Where the background icon lives: the Windows tray or the macOS menu bar.
TRAY = "menu bar" if compat.IS_MAC else "tray"


def page_header(title: str, subtitle: str, *actions) -> QHBoxLayout:
    t = vbox(label(title, "H1"), label(subtitle, "Muted"), spacing=2)
    return hbox(t, None, *actions, spacing=10)


def card(*children, margins=(20, 18, 20, 18), spacing=12) -> QFrame:
    f = QFrame()
    f.setObjectName("Card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for c in children:
        if c is None:
            lay.addStretch()
        elif isinstance(c, QWidget):
            lay.addWidget(c)
        else:
            lay.addLayout(c)
    return f


def setup_table(t: QTableWidget):
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setShowGrid(False)
    t.setFrameShape(QFrame.NoFrame)
    t.horizontalHeader().setHighlightSections(False)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.setWordWrap(False)


# ================================================================ schedules
class DaySelector(QWidget):
    changed = pyqtSignal(list)

    def __init__(self, days: List[int]):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.btns = []
        for i, n in enumerate(sched.DAY_NAMES):
            b = QPushButton(n)
            b.setCheckable(True)
            b.setChecked(i in days)
            b.setFixedSize(46, 32)
            b.setStyleSheet(day_button_style().replace("border-radius: 15px", "border-radius: 8px"))
            b.toggled.connect(self._emit)
            lay.addWidget(b)
            self.btns.append(b)
        lay.addSpacing(8)
        for text, ds in (("Weekdays", [0, 1, 2, 3, 4]), ("Weekend", [5, 6]), ("All", list(range(7)))):
            q = button(text, variant="link", slot=lambda _, ds=ds: self.set_days(ds))
            lay.addWidget(q)
        lay.addStretch()

    def set_days(self, days):
        for i, b in enumerate(self.btns):
            b.blockSignals(True)
            b.setChecked(i in days)
            b.blockSignals(False)
        self._emit()

    def days(self) -> List[int]:
        return [i for i, b in enumerate(self.btns) if b.isChecked()]

    def _emit(self, *_):
        self.changed.emit(self.days())


def _qtime(s: str) -> QTime:
    try:
        h, m = s.split(":")[:2]
        return QTime(int(h), int(m))
    except Exception:
        return QTime(9, 0)


class ScheduleDialog(QDialog):
    def __init__(self, parent, workflows, schedule: Optional[sched.Schedule] = None, workflow_id: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Schedule")
        self.s = copy.deepcopy(schedule) if schedule else sched.Schedule(workflow_id=workflow_id)
        if not schedule and workflow_id:
            self.s.workflow_id = workflow_id
        s = self.s
        self.name = QLineEdit(s.name)
        self.name.setPlaceholderText("e.g. Join class on weekdays")
        self.wf = QComboBox()
        for w in workflows:
            self.wf.addItem(w.name, w.id)
        self.wf.setCurrentIndex(max(0, self.wf.findData(s.workflow_id)))
        self.kind = QComboBox()
        for k, v in sched.KINDS:
            self.kind.addItem(v, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(s.kind)))
        self.date = QDateEdit(QDate.fromString(s.date, "yyyy-MM-dd") if s.date else QDate.currentDate())
        self.date.setCalendarPopup(True)
        self.date.setDisplayFormat("ddd, dd MMM yyyy")
        self.time = QTimeEdit(_qtime(s.time))
        self.time.setDisplayFormat("HH:mm")
        self.days = DaySelector(s.days)
        self.interval = QSpinBox()
        self.interval.setRange(1, 100000)
        self.interval.setSuffix(" minutes")
        self.interval.setValue(s.interval_minutes)
        self.win_on = ToggleSwitch(s.window_enabled, small=True)
        self.win_start = QTimeEdit(_qtime(s.window_start))
        self.win_end = QTimeEdit(_qtime(s.window_end))
        for w in (self.win_start, self.win_end):
            w.setDisplayFormat("HH:mm")
        self.delay = QSpinBox()
        self.delay.setRange(0, 3600)
        self.delay.setSuffix(" seconds")
        self.delay.setValue(s.startup_delay)
        self.enabled = ToggleSwitch(s.enabled, small=True)
        self.preview = QLabel()
        self.preview.setObjectName("InfoBox")
        self.preview.setWordWrap(True)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        self.rows = {}

        def add(key, text, w):
            r = grid.rowCount()
            lab = label(text, "FieldLabel")
            grid.addWidget(lab, r, 0, Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(w, r, 1)
            self.rows[key] = (lab, w)

        add("name", "Name", self.name)
        add("wf", "Workflow", self.wf)
        add("kind", "Run", self.kind)
        add("date", "Date", self.date)
        add("time", "Time", self.time)
        add("days", "Days", self.days)
        add("interval", "Every", self.interval)
        winbox = QWidget()
        winbox.setLayout(hbox(self.win_on, label("Only between", "Muted"), self.win_start, label("and", "Muted"),
                              self.win_end, None, spacing=8))
        add("window", "Active hours", winbox)
        add("delay", "Delay after login", self.delay)
        enbox = QWidget()
        enbox.setLayout(hbox(self.enabled, label("Schedule is active", "Muted"), None, spacing=8))
        add("enabled", "Enabled", enbox)
        grid.setColumnStretch(1, 1)

        ok = button("Save schedule", "check", "primary", slot=self._accept)
        cancel = button("Cancel", slot=self.reject)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(16)
        lay.addLayout(hbox(IconBadge("calendar", theme.palette().accent, 38, 10),
                           vbox(label("Schedule an automation", "H2"),
                                label("Runs are handled by AutoPilot Pro - no batch files needed.", "Muted"), spacing=0),
                           None, spacing=12))
        lay.addLayout(grid)
        lay.addWidget(self.preview)
        lay.addLayout(hbox(None, cancel, ok))
        for sig in (self.kind.currentIndexChanged, self.date.dateChanged, self.time.timeChanged,
                    self.days.changed, self.interval.valueChanged, self.win_on.toggled,
                    self.win_start.timeChanged, self.win_end.timeChanged, self.delay.valueChanged,
                    self.enabled.toggled):
            sig.connect(self._update)
        self._update()
        fit_to_screen(self, 640, min_width=620)

    def _collect(self) -> sched.Schedule:
        s = self.s
        s.name = self.name.text().strip()
        s.workflow_id = self.wf.currentData() or ""
        s.kind = self.kind.currentData()
        s.date = self.date.date().toString("yyyy-MM-dd")
        s.time = self.time.time().toString("HH:mm")
        s.days = self.days.days()
        s.interval_minutes = self.interval.value()
        s.window_enabled = self.win_on.isChecked()
        s.window_start = self.win_start.time().toString("HH:mm")
        s.window_end = self.win_end.time().toString("HH:mm")
        s.startup_delay = self.delay.value()
        s.enabled = self.enabled.isChecked()
        return s

    def _update(self, *_):
        k = self.kind.currentData()
        vis = {
            "date": k == "once", "time": k in ("once", "daily", "weekly"),
            "days": k in ("weekly", "interval", "startup"), "interval": k == "interval",
            "window": k in ("interval", "startup"), "delay": k == "startup",
        }
        for key, (lab, w) in self.rows.items():
            show = vis.get(key, True)
            lab.setVisible(show)
            w.setVisible(show)
        s = self._collect()
        text = f"<b>{sched.describe(s)}</b>"
        if k == "startup":
            text += (f"<br>AutoPilot Pro will start with {compat.OS_NAME} (minimised to the {TRAY}) and run this automation "
                     "when the day and time match - exactly like a startup batch check.")
        else:
            nr = sched.next_run(s)
            text += f"<br>Next run: {nr:%A %d %B %Y, %H:%M}" if nr else "<br>No upcoming run."
            text += "<br><span>AutoPilot Pro must be running (it can stay in the system tray).</span>"
        self.preview.setText(text)
        self.adjustSize()

    def _accept(self):
        s = self._collect()
        if not s.workflow_id:
            QMessageBox.warning(self, "Schedule", "Choose a workflow to run.")
            return
        if s.kind in ("weekly", "interval", "startup") and not s.days:
            QMessageBox.warning(self, "Schedule", "Select at least one day.")
            return
        self.accept()

    def result_schedule(self) -> sched.Schedule:
        return self._collect()


class SchedulesPage(QWidget):
    new_requested = pyqtSignal()
    edit_requested = pyqtSignal(str)
    delete_requested = pyqtSignal(str)
    toggled = pyqtSignal(str, bool)
    run_now = pyqtSignal(str)

    def __init__(self, store: sched.ScheduleStore, repo):
        super().__init__()
        self.store, self.repo = store, repo
        new = button("New Schedule", "plus", "primary", slot=self.new_requested.emit)
        new.setMinimumHeight(38)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["", "Name", "Workflow", "When", "Next run", "Last run"])
        setup_table(self.table)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(3, QHeaderView.Stretch)
        h.setSectionResizeMode(0, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 66)
        self.table.cellDoubleClicked.connect(lambda r, c: self.edit_requested.emit(self._sid(r)))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.empty = EmptyState("calendar", "No schedules yet",
                                f"Run automations automatically: at {compat.OS_NAME} login, on weekdays, at set times or on "
                                "an interval - with active hours like 10:45–12:15.",
                                button("Create a schedule", "plus", "primary", slot=self.new_requested.emit))
        self.edit_btn = button("Edit", "edit", slot=lambda: self._sel(self.edit_requested))
        self.run_btn = button("Run now", "play", slot=lambda: self._sel(self.run_now))
        self.del_btn = button("Delete", "trash", slot=lambda: self._sel(self.delete_requested))
        self.status = QLabel()
        self.status.setObjectName("Muted")
        tbl_card = card(self.table, hbox(self.edit_btn, self.run_btn, self.del_btn, None, self.status),
                        margins=(8, 8, 8, 10))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(18)
        lay.addLayout(page_header("Schedules", "Automations that run on their own.", new))
        lay.addWidget(self.empty, 1)
        lay.addWidget(tbl_card, 1)
        self.tbl_card = tbl_card

    def _sid(self, row) -> str:
        it = self.table.item(row, 1)
        return it.data(Qt.UserRole) if it else ""

    def _sel(self, signal):
        r = self.table.currentRow()
        if r >= 0:
            signal.emit(self._sid(r))

    def _menu(self, pos):
        from PyQt5.QtWidgets import QMenu
        r = self.table.rowAt(pos.y())
        if r < 0:
            return
        sid = self._sid(r)
        m = QMenu(self)
        m.addAction("Edit…", lambda: self.edit_requested.emit(sid))
        m.addAction("Run now", lambda: self.run_now.emit(sid))
        m.addSeparator()
        m.addAction("Delete", lambda: self.delete_requested.emit(sid))
        m.exec_(self.table.viewport().mapToGlobal(pos))
        m.deleteLater()

    def refresh(self, startup_registered: bool = False):
        items = self.store.items
        self.empty.setVisible(not items)
        self.tbl_card.setVisible(bool(items))
        self.table.setRowCount(len(items))
        names = {w.id: w.name for w in self.repo.list()}
        for r, s in enumerate(items):
            tog = ToggleSwitch(s.enabled, small=True)
            tog.toggled.connect(lambda on, sid=s.id: self.toggled.emit(sid, on))
            holder = QWidget()
            holder.setLayout(hbox(tog, margins=(10, 0, 6, 0)))
            self.table.setCellWidget(r, 0, holder)
            n = QTableWidgetItem(s.name or "(unnamed)")
            n.setData(Qt.UserRole, s.id)
            kind_icon = {"startup": "power", "once": "clock", "daily": "calendar", "weekly": "calendar",
                         "interval": "refresh"}.get(s.kind, "calendar")
            n.setIcon(icons.icon(kind_icon, theme.palette().accent, 16))
            self.table.setItem(r, 1, n)
            self.table.setItem(r, 2, QTableWidgetItem(names.get(s.workflow_id, "⚠ missing workflow")))
            self.table.setItem(r, 3, QTableWidgetItem(sched.describe(s)))
            nr = sched.next_run(s)
            nxt = (f"At next {compat.OS_NAME} login" if s.enabled else "–") if s.kind == "startup" else \
                (nr.strftime("%a %d %b, %H:%M") if nr else "–")
            self.table.setItem(r, 4, QTableWidgetItem(nxt))
            last = dt.datetime.fromtimestamp(s.last_run).strftime("%d %b, %H:%M") if s.last_run else "Never"
            self.table.setItem(r, 5, QTableWidgetItem(last + (f"  ·  {s.last_status}" if s.last_status else "")))
            self.table.setRowHeight(r, 44)
        self.status.setText(f"Starts with {compat.OS_NAME}: " + ("yes" if startup_registered else "no"))


# ===================================================================== logs
class LogsPage(QWidget):
    clear_requested = pyqtSignal()

    def __init__(self, history, repo):
        super().__init__()
        self.history, self.repo = history, repo
        self.runs = []
        self.filter_wf = QComboBox()
        self.filter_wf.setMinimumWidth(200)
        self.filter_status = QComboBox()
        for s in ("All statuses", "Completed", "Failed", "Stopped"):
            self.filter_status.addItem(s)
        self.filter_wf.currentIndexChanged.connect(self.refresh)
        self.filter_status.currentIndexChanged.connect(self.refresh)
        clear = button("Clear history", "trash", slot=self.clear_requested.emit)
        export = button("Export log", "export", slot=self._export)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Workflow", "Started", "Status", "Duration", "Trigger"])
        setup_table(self.table)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeToContents)
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.currentCellChanged.connect(lambda r, *_: self._show(r))
        self.detail_title = label("Select a run", "H3")
        self.detail_pill = StatusPill("", "neutral")
        self.detail_meta = label("", "Muted")
        self.log = LogView()
        left = card(hbox(self.filter_wf, self.filter_status, None, spacing=8), self.table, margins=(10, 12, 10, 10))
        right = card(hbox(vbox(self.detail_title, self.detail_meta, spacing=2), None, self.detail_pill),
                     divider(), self.log, margins=(14, 14, 10, 10), spacing=10)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([560, 640])
        split.setHandleWidth(14)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(18)
        lay.addLayout(page_header("Execution Logs", "Every run, step by step.", export, clear))
        lay.addWidget(split, 1)

    def refresh(self, *_, select_run: str = ""):
        cur = self.filter_wf.currentData()
        self.filter_wf.blockSignals(True)
        self.filter_wf.clear()
        self.filter_wf.addItem("All workflows", "")
        for w in self.repo.list():
            self.filter_wf.addItem(w.name, w.id)
        self.filter_wf.setCurrentIndex(max(0, self.filter_wf.findData(cur)))
        self.filter_wf.blockSignals(False)
        st = self.filter_status.currentText()
        runs = self.history.list(self.filter_wf.currentData() or None, limit=500)
        if st != "All statuses":
            runs = [r for r in runs if r.get("status") == st]
        self.runs = runs
        pal = theme.palette()
        self.table.setRowCount(len(runs))
        for r, run in enumerate(runs):
            s = run.get("status", "")
            col = {"Completed": pal.success, "Failed": pal.danger, "Stopped": pal.warning}.get(s, pal.text)
            vals = [run.get("workflow_name", ""), dt.datetime.fromtimestamp(run["started"]).strftime("%d %b %Y  %H:%M:%S"),
                    s, fmt_duration(run.get("duration", 0)), run.get("trigger", "")]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 2:
                    it.setForeground(QColor(col))
                    it.setIcon(icons.icon(STATUS_TONE.get(s, ("", "", "info-circle"))[2], col, 15))
                self.table.setItem(r, c, it)
            self.table.setRowHeight(r, 38)
        if runs:
            idx = next((i for i, r in enumerate(runs) if r.get("run_id") == select_run), 0)
            self.table.setCurrentCell(idx, 0)
            self._show(idx)
        else:
            self.log.set_entries([])
            self.detail_title.setText("No runs yet")
            self.detail_meta.setText("")
            self.detail_pill.setVisible(False)

    def _show(self, r):
        if r < 0 or r >= len(self.runs):
            return
        run = self.runs[r]
        self.detail_title.setText(run.get("workflow_name", ""))
        self.detail_meta.setText(
            f"{dt.datetime.fromtimestamp(run['started']):%A %d %B %Y, %H:%M:%S}  ·  {fmt_duration(run.get('duration'))}"
            f"  ·  {run.get('actions', 0)} actions  ·  {run.get('errors', 0)} errors  ·  {run.get('retries', 0)} retries")
        text, tone, ic_ = STATUS_TONE.get(run.get("status"), (run.get("status"), "neutral", "info-circle"))
        self.detail_pill.set(text, tone, ic_)
        self.detail_pill.setVisible(True)
        self.log.set_entries(run.get("logs", []))

    def _export(self):
        f, _ = QFileDialog.getSaveFileName(self, "Export log", "autopilot_log.txt", "Text (*.txt)")
        if f:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(self.log.model_.text())


# ================================================================= settings
class Swatch(QAbstractButton):
    def __init__(self, name: str, color: str):
        super().__init__()
        self.name, self.color = name, color
        self.setCheckable(True)
        self.setFixedSize(104, 60)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(name)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = theme.palette()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(pal.accent if self.isChecked() else pal.border_strong), 2 if self.isChecked() else 1))
        p.setBrush(QColor(pal.surface))
        p.drawRoundedRect(r, 10, 10)
        chrome = theme.mix(self.color, "#060A13", 0.86)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(chrome))
        p.drawRoundedRect(QRectF(r.left() + 8, r.top() + 8, 26, 26), 7, 7)
        p.setBrush(QColor(self.color))
        p.drawEllipse(QRectF(r.left() + 15, r.top() + 15, 12, 12))
        p.setPen(QColor(pal.text))
        p.setFont(theme.font(12, 63))
        p.drawText(QRectF(r.left() + 8, r.top() + 38, r.width() - 12, 20), Qt.AlignLeft | Qt.AlignVCenter, self.name)


class SettingsPage(QWidget):
    changed = pyqtSignal(str, object)

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(28, 24, 28, 28)
        col.setSpacing(18)
        col.addLayout(page_header("Settings", "Preferences for the whole application."))

        # appearance
        self.mode_light = button("Light", "sun")
        self.mode_dark = button("Dark", "moon")
        for b, m in ((self.mode_light, "light"), (self.mode_dark, "dark")):
            b.setCheckable(True)
            b.setMinimumWidth(110)
            b.clicked.connect(lambda _, m=m: self._mode(m))
        self.swatches = []
        sw_row = QHBoxLayout()
        sw_row.setSpacing(10)
        grp = QButtonGroup(self)
        for name, color in theme.ACCENTS.items():
            s = Swatch(name, color)
            s.setChecked(settings.get("theme") == name)
            s.clicked.connect(lambda _, n=name: self.changed.emit("theme", n))
            grp.addButton(s)
            sw_row.addWidget(s)
            self.swatches.append(s)
        sw_row.addStretch()
        col.addWidget(card(label("Appearance", "H3"),
                           self._row("Mode", hbox(self.mode_light, self.mode_dark, None, spacing=8)),
                           label("Colour theme"), sw_row,
                           self._toggle("show_grid", "Show grid on the canvas"),
                           self._toggle("snap_to_grid", "Snap steps to the grid"),
                           self._toggle("custom_titlebar", "Integrated title bar (takes effect after restart)")))

        # discord
        self.webhook = QLineEdit(settings.get("discord_webhook", ""))
        self.webhook.setPlaceholderText("https://discord.com/api/webhooks/…")
        self.webhook.editingFinished.connect(lambda: self.changed.emit("discord_webhook", self.webhook.text().strip()))
        test = button("Send test", "discord", slot=self._test_webhook)
        self.botname = QLineEdit(settings.get("discord_username", ""))
        self.botname.editingFinished.connect(lambda: self.changed.emit("discord_username", self.botname.text().strip()))
        col.addWidget(card(label("Discord", "H3"),
                           label("Default webhook used by every Discord step and failure alert that does not set its own.",
                                 "Muted", wrap=True),
                           self._row("Webhook URL", hbox(self.webhook, test, spacing=8)),
                           self._row("Bot name", self.botname)))

        # automation
        self.type_engine = self._combo("default_type_engine", ic.TYPE_ENGINES, ic.UNAVAILABLE)
        self.mouse_engine = self._combo("default_mouse_engine", ic.ENGINES, ic.UNAVAILABLE)
        self.step = QDoubleSpinBox()
        self.step.setRange(0, 5)
        self.step.setDecimals(2)
        self.step.setSuffix(" s")
        self.step.setValue(float(settings.get("step_delay", 0.02)))
        self.step.valueChanged.connect(lambda v: self.changed.emit("step_delay", v))
        col.addWidget(card(label("Automation", "H3"),
                           self._row("Default typing engine (new steps)", self.type_engine),
                           self._row("Default mouse engine (new steps)", self.mouse_engine),
                           self._row("Pause between steps", self.step),
                           self._toggle("failsafe", "Fail-safe: slam the mouse into a screen corner to abort a run"),
                           self._toggle("minimize_during_run", "Minimise AutoPilot Pro while a workflow runs"),
                           self._toggle("verbose_errors", "Log full error tracebacks (debug)")))

        # startup
        col.addWidget(card(label("Startup & background", "H3"),
                           self._toggle("launch_at_login", f"Start AutoPilot Pro when I sign in to {compat.OS_NAME} ({TRAY})"),
                           self._toggle("close_to_tray", f"Closing the window keeps AutoPilot Pro running in the {TRAY}"),
                           self._toggle("autosave", "Save workflow changes automatically"),
                           label(f"Startup schedules register AutoPilot Pro with {compat.OS_NAME} automatically.", "Subtle", wrap=True)))

        # browsers
        rows = []
        for key, name in (("chrome", "Google Chrome"), ("edge", "Microsoft Edge"), ("brave", "Brave")):
            e = QLineEdit(settings.get(f"{key}_path", ""))
            found = br.find_executable(key) or "not found"
            e.setPlaceholderText(f"Auto-detected: {found}")
            e.editingFinished.connect(lambda e=e, k=key: self.changed.emit(f"{k}_path", e.text().strip()))
            b = tool_button("folder-open", "Browse", slot=lambda _=False, e=e, k=key: self._browse(e, k))
            rows.append(self._row(f"{name} executable", hbox(e, b, spacing=6)))
        col.addWidget(card(label("Browsers", "H3"), *rows))

        # data
        open_data = button("Open data folder", "folder-open",
                           slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.DATA_DIR))))
        col.addWidget(card(label("Data", "H3"),
                           label(f"Workflows, images, schedules and history are stored in:\n{paths.DATA_DIR}", "Muted", wrap=True),
                           hbox(open_data, None)))
        col.addStretch()
        area.setWidget(inner)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(area)
        self.sync_mode()

    def sync_mode(self):
        m = self.settings.get("mode", "light")
        self.mode_light.setChecked(m == "light")
        self.mode_dark.setChecked(m == "dark")
        for b in (self.mode_light, self.mode_dark):
            b.setProperty("variant", "primary" if b.isChecked() else "")
            b.style().unpolish(b)
            b.style().polish(b)
        set_icon(self.mode_light, "sun", "#FFFFFF" if m == "light" else "text_muted", 16)
        set_icon(self.mode_dark, "moon", "#FFFFFF" if m == "dark" else "text_muted", 16)
        for s in self.swatches:
            s.setChecked(s.name == self.settings.get("theme"))
            s.update()

    def _mode(self, m):
        self.changed.emit("mode", m)

    def _row(self, text, w) -> QHBoxLayout:
        lab = QLabel(text)
        lab.setMinimumWidth(200)
        lab.setWordWrap(True)
        return hbox(lab, w, spacing=16)

    def _toggle(self, key, text) -> QHBoxLayout:
        t = ToggleSwitch(bool(self.settings.get(key)), small=True)
        t.toggled.connect(lambda on: self.changed.emit(key, on))
        setattr(self, f"t_{key}", t)
        return hbox(t, QLabel(text), None, spacing=12)

    def _combo(self, key, options, disabled=None) -> QComboBox:
        c = QComboBox()
        fill_combo(c, options, disabled, self.settings.get(key))
        c.currentIndexChanged.connect(lambda _: self.changed.emit(key, c.currentData()))
        return c

    def _browse(self, edit, key):
        if compat.IS_MAC:
            f, _ = QFileDialog.getOpenFileName(self, "Browser application", "/Applications", "Applications (*.app)")
        else:
            f, _ = QFileDialog.getOpenFileName(self, "Browser executable", "", "Programs (*.exe)")
        if f:
            edit.setText(f if compat.IS_MAC else f.replace("/", "\\"))
            self.changed.emit(f"{key}_path", edit.text())

    def _test_webhook(self):
        from ..services import discord
        url = self.webhook.text().strip()
        self.changed.emit("discord_webhook", url)
        if not url:
            QMessageBox.warning(self, "Discord", "Paste a webhook URL first.")
            return
        try:
            discord.send(url, "✅ AutoPilot Pro is connected to this channel.",
                         username=self.botname.text().strip() or None)
            QMessageBox.information(self, "Discord", "Test message sent.")
        except Exception as e:
            QMessageBox.critical(self, "Discord", f"Could not send the message:\n{e}")


class AboutPage(QWidget):
    def __init__(self):
        super().__init__()
        self.logo = QLabel()
        self.logo.setFixedSize(72, 72)
        title = label(APP_NAME, "H1")
        ver = label(f"Version {__version__}  ·  {APP_TAGLINE}", "Muted")
        body = label("A visual desktop automation builder. Chain browser, vision, keyboard, mouse and Discord steps "
                     "into flows with branches, retries and error handling - then run them on demand, on a "
                     f"schedule or at {compat.OS_NAME} startup.", wrap=True)
        body.setMaximumWidth(640)
        tech = label("Built with PyQt5 · PyAutoGUI · PyDirectInput · OpenCV · Pillow · Requests", "Subtle")
        shortcuts = QLabel((
            "<b>Keyboard shortcuts</b><br>"
            "Ctrl+N new workflow · Ctrl+S save · Ctrl+O open/import · F5 run · Shift+F5 stop · F6 pause/resume<br>"
            "Ctrl+V paste screenshot (into the selected step, or as a new Find Widget step)<br>"
            "Ctrl+Z / Ctrl+Y undo / redo · Ctrl+D duplicate step · Delete remove · Ctrl+0 fit to view · Ctrl+L tidy layout"
        ).replace("Ctrl+", f"{compat.MOD_LABEL}+"))
        shortcuts.setObjectName("InfoBox")
        shortcuts.setWordWrap(True)
        shortcuts.setMaximumWidth(640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(14)
        lay.addLayout(hbox(self.logo, vbox(title, ver, spacing=2), None, spacing=16))
        lay.addWidget(body)
        lay.addWidget(shortcuts)
        lay.addWidget(tech)
        lay.addStretch()
        self.apply_theme()

    def apply_theme(self):
        self.logo.setPixmap(icons.logo_pixmap(theme.palette().accent, 72))
