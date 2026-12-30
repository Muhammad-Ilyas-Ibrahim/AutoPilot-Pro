"""Main application window: wires pages, editors, runner and scheduler together."""
from __future__ import annotations

import sys
import time
from typing import Dict, Optional

from PyQt5.QtCore import QEvent, QPointF, Qt, QTimer
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
                             QMainWindow, QMenu, QMessageBox, QSplitter, QStackedWidget, QSystemTrayIcon,
                             QTabBar, QVBoxLayout, QWidget, QShortcut)

from .. import APP_NAME
from ..core.action import get_action
from ..core.workflow import Workflow, new_workflow
from ..services import scheduler as sched
from ..services import startup, storage
from . import capture, icons, theme, widgets
from .chrome import AppRoot, Sidebar, TitleBar, enable_native_frame, handle_native_event
from .editor import WorkflowEditor, actions_menu
from .inspector import Inspector
from .log_panel import BottomPanel
from .pages import AboutPage, LogsPage, ScheduleDialog, SchedulesPage, SettingsPage
from .runner import RunManager, ScheduleDriver
from .widgets import EmptyState, button, set_icon
from .workflow_list import WorkflowList

PAGES = ["workflows", "schedules", "logs", "settings", "about"]


class MainWindow(QMainWindow):
    def __init__(self, settings: storage.Settings, repo: storage.WorkflowRepository,
                 store: sched.ScheduleStore, history: storage.RunHistory, startup_launch: bool = False):
        super().__init__()
        self.settings, self.repo, self.store, self.history = settings, repo, store, history
        self.custom_frame = bool(settings.get("custom_titlebar", True)) and sys.platform == "win32"
        self.editors: Dict[str, WorkflowEditor] = {}
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icons.app_icon(theme.palette().accent))
        self.setMinimumSize(900, 560)
        self._list_user_choice: Optional[bool] = None   # None = automatic
        if self.custom_frame:
            self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint
                                | Qt.WindowMinMaxButtonsHint)

        # ------------------------------------------------------------ chrome
        root = AppRoot()
        self.setCentralWidget(root)
        self.titlebar = TitleBar(self.custom_frame)
        self.sidebar = Sidebar(settings.get("mode", "light"), settings.get("theme", "Blue Aura"))
        self.content = QWidget()
        self.content.setObjectName("ContentArea")
        self.content.setAttribute(Qt.WA_StyledBackground, True)
        self.pages = QStackedWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.pages)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.sidebar)
        body.addWidget(self.content, 1)
        rl = QVBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(self.titlebar)
        rl.addLayout(body, 1)

        # ------------------------------------------------------------- pages
        self.pages.addWidget(self._build_workflows_page())
        self.schedules_page = SchedulesPage(store, repo)
        self.logs_page = LogsPage(history, repo)
        self.settings_page = SettingsPage(settings)
        self.about_page = AboutPage()
        for p in (self.schedules_page, self.logs_page, self.settings_page, self.about_page):
            self.pages.addWidget(p)

        # ---------------------------------------------------------- services
        self.runner = RunManager(repo, settings, history)
        self.driver = ScheduleDriver(store, repo, self.runner)
        self._wire()
        self._shortcuts()
        self._build_tray()

        self.refresh_workflows()
        for wf_id in settings.get("open_tabs", []) or []:
            if repo.exists(wf_id):
                self.open_workflow(wf_id)
        if not self.editors and repo.list():
            self.open_workflow(repo.list()[0].id)
        self._update_empty()
        self.driver.start(launched_at_startup=startup_launch)
        self.sync_startup_registration()

    # ================================================================ build
    def _build_workflows_page(self) -> QWidget:
        self.wlist = WorkflowList()
        self.doc_tabs = QTabBar()
        self.doc_tabs.setObjectName("DocTabs")
        self.doc_tabs.setTabsClosable(True)
        self.doc_tabs.setMovable(True)
        self.doc_tabs.setExpanding(False)
        self.doc_tabs.setDrawBase(False)
        self.doc_tabs.setDocumentMode(True)
        self.doc_tabs.currentChanged.connect(self._tab_changed)
        self.doc_tabs.tabCloseRequested.connect(self.close_tab)
        self.editor_stack = QStackedWidget()
        self.empty = EmptyState("workflow", "No workflow open",
                                "Create a new workflow or pick one from My Automations.",
                                button("New Workflow", "plus", "primary", slot=self.new_workflow))
        self.editor_stack.addWidget(self.empty)
        center = QFrame()
        center.setObjectName("Panel")
        cl = QVBoxLayout(center)
        cl.setContentsMargins(1, 6, 1, 1)
        cl.setSpacing(0)
        tabrow = QHBoxLayout()
        tabrow.setContentsMargins(6, 0, 10, 0)
        self.list_toggle = widgets.tool_button("layers", "Show / hide My Automations", checkable=True,
                                               slot=self._toggle_list)
        self.list_toggle.setChecked(True)
        tabrow.addWidget(self.list_toggle)
        tabrow.addWidget(self.doc_tabs)
        tabrow.addStretch()
        cl.addLayout(tabrow)
        cl.addWidget(widgets.divider())
        cl.addWidget(self.editor_stack, 1)
        self.inspector = Inspector(self.repo, self.settings)
        self.inspector.setMinimumWidth(300)
        self.bottom = BottomPanel(self.history, self.store)
        self.bottom.setMinimumHeight(150)

        top = QSplitter(Qt.Horizontal)
        top.addWidget(self.wlist)
        top.addWidget(center)
        top.addWidget(self.inspector)
        top.setStretchFactor(1, 1)
        top.setSizes([250, 820, 400])
        top.setHandleWidth(8)
        top.setChildrenCollapsible(False)
        self.top_split = top
        vs = QSplitter(Qt.Vertical)
        vs.addWidget(top)
        vs.addWidget(self.bottom)
        vs.setStretchFactor(0, 1)
        vs.setSizes([720, 230])
        self.v_split = vs
        vs.setHandleWidth(8)
        vs.setChildrenCollapsible(False)
        self._split_user = False
        vs.splitterMoved.connect(lambda *_: setattr(self, "_split_user", True))
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(10, 10, 10, 10)
        pl.addWidget(vs)
        return page

    def _wire(self):
        tb = self.titlebar
        tb.b_new.clicked.connect(self.new_workflow)
        tb.b_open.clicked.connect(self._open_menu)
        tb.b_save.clicked.connect(self.save_current)
        tb.b_export.clicked.connect(lambda: self.export_workflow(self._current_id()))
        tb.b_import.clicked.connect(self.import_workflow)
        tb.b_run.clicked.connect(self._run_clicked)
        tb.b_pause.clicked.connect(self.pause_toggle)
        tb.b_history.clicked.connect(lambda: self.navigate("logs"))
        if self.custom_frame:
            tb.b_min.clicked.connect(self.showMinimized)
            tb.b_max.clicked.connect(lambda: self.showNormal() if self.isMaximized() else self.showMaximized())
            tb.b_close.clicked.connect(self.close)

        sb = self.sidebar
        sb.navigate.connect(self.navigate)
        sb.mode_changed.connect(lambda m: self.on_setting("mode", m))
        sb.theme_changed.connect(lambda t: self.on_setting("theme", t))

        wl = self.wlist
        wl.open_requested.connect(self.open_workflow)
        wl.run_requested.connect(self.run_workflow)
        wl.rename_requested.connect(self.rename_workflow)
        wl.duplicate_requested.connect(self.duplicate_workflow)
        wl.delete_requested.connect(self.delete_workflow)
        wl.export_requested.connect(self.export_workflow)
        wl.schedule_requested.connect(self.new_schedule)
        wl.toggled.connect(self.set_workflow_enabled)
        wl.group_changed.connect(self.set_workflow_group)
        wl.new_group_requested.connect(self.new_group)
        wl.group_renamed.connect(self.rename_group)
        wl.group_deleted.connect(self.delete_group)
        wl.import_requested.connect(self.import_workflow)
        wl.new_requested.connect(self.new_workflow)

        ins = self.inspector
        ins.node_changed.connect(self._node_changed)
        ins.workflow_meta_changed.connect(self._meta_changed)
        ins.test_requested.connect(self.test_node)
        ins.close_requested.connect(self._close_inspector)
        ins.schedule_requested.connect(self.new_schedule)
        ins.run_requested.connect(self.run_current)

        bp = self.bottom
        bp.run_again.connect(self.run_current)
        bp.view_details.connect(self._view_details)
        bp.pause_toggle.connect(self.pause_toggle)
        bp.stop.connect(self.stop_run)
        bp.add_schedule.connect(lambda: self.new_schedule(self._current_id()))
        bp.edit_schedule.connect(self.edit_schedule)
        bp.toggle_schedule.connect(self.toggle_schedule)

        sp = self.schedules_page
        sp.new_requested.connect(lambda: self.new_schedule(self._current_id() or ""))
        sp.edit_requested.connect(self.edit_schedule)
        sp.delete_requested.connect(self.delete_schedule)
        sp.toggled.connect(self.toggle_schedule)
        sp.run_now.connect(self._run_schedule_now)
        self.logs_page.clear_requested.connect(self._clear_history)
        self.settings_page.changed.connect(self.on_setting)

        r = self.runner
        r.started.connect(self._run_started)
        r.log.connect(self.bottom.log.append)
        r.node_state.connect(self._run_node_state)
        r.status.connect(self._run_status)
        r.finished.connect(self._run_finished)
        r.queue_changed.connect(lambda n: self._set_header_status())
        self.driver.fired.connect(lambda s, w: self._notify(f"Schedule started: {w}", s))
        self.driver.skipped.connect(lambda m: self.statusTip_(m))

        self.autosave = QTimer(self)
        self.autosave.setSingleShot(True)
        self.autosave.setInterval(900)
        self.autosave.timeout.connect(self._autosave)
        theme.manager().changed.connect(self._theme_changed)

    def _shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.activated.connect(fn)
            return s
        sc("Ctrl+N", self.new_workflow)
        sc("Ctrl+S", self.save_current)
        sc("Ctrl+O", self.import_workflow)
        sc("Ctrl+E", lambda: self.export_workflow(self._current_id()))
        sc("F5", self.run_current)
        sc("Shift+F5", self.stop_run)
        sc("F6", self.pause_toggle)
        sc("Ctrl+Z", lambda: self._ed(lambda e: e.undo()))
        sc("Ctrl+Y", lambda: self._ed(lambda e: e.redo()))
        sc("Ctrl+Shift+Z", lambda: self._ed(lambda e: e.redo()))
        sc("Ctrl+D", lambda: self._ed(lambda e: e.scene.duplicate_nodes(e.scene.selected_node_ids())))
        sc("Ctrl+0", lambda: self._ed(lambda e: e.view.fit_all()))
        sc("Ctrl+L", lambda: self._ed(lambda e: e.auto_layout()))
        sc("Ctrl+A", lambda: self._ed(lambda e: [i.setSelected(True) for i in e.scene.items_by_id.values()]))
        sc("Ctrl+V", self.paste)

    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(icons.app_icon(theme.palette().accent), self)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        self.tray_menu = m
        m.aboutToShow.connect(self._fill_tray_menu)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda reason: self.show_window() if reason in (
            QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.show()

    def _fill_tray_menu(self):
        m = self.tray_menu
        # QMenu.clear() deletes plain actions but not submenus: free those, or each open leaks one.
        for sub in m.findChildren(QMenu, options=Qt.FindDirectChildrenOnly):
            sub.deleteLater()
        m.clear()
        pal = theme.palette()
        m.addAction(icons.icon("home", pal.text_muted), f"Open {APP_NAME}", self.show_window)
        run = m.addMenu(icons.icon("play", pal.accent), "Run workflow")
        for wf in self.repo.list():
            run.addAction(wf.name, lambda wid=wf.id: self.run_workflow(wid))
        if self.runner.running:
            m.addAction(icons.icon("stop", pal.danger), "Stop current run", self.stop_run)
        m.addSeparator()
        m.addAction("Quit", self.quit_app)

    def statusTip_(self, msg):
        self.bottom.log.append({"t": time.time(), "level": "warning", "msg": msg, "node": None})

    # ============================================================ window frame
    def showEvent(self, e):
        super().showEvent(e)
        if self.custom_frame and not getattr(self, "_frame_ready", False):
            self._frame_ready = enable_native_frame(self)

    def nativeEvent(self, event_type, message):
        if self.custom_frame and getattr(self, "_frame_ready", False):
            handled, result = handle_native_event(self, message, self.titlebar)
            if handled:
                return True, result
        return super().nativeEvent(event_type, message)

    def changeEvent(self, e):
        if e.type() == QEvent.WindowStateChange:
            self.titlebar.set_maximized(self.isMaximized())
        super().changeEvent(e)

    def show_window(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if not self._quitting and self.settings.get("close_to_tray", True) and self.tray:
            e.ignore()
            self._save_all_quietly()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self.tray.showMessage(APP_NAME, "Still running in the tray so schedules keep working. "
                                                "Right-click the tray icon to quit.", QSystemTrayIcon.Information, 4000)
            return
        if not self._confirm_quit():
            e.ignore()
            self._quitting = False
            return
        self._shutdown()
        e.accept()
        QApplication.instance().quit()

    def quit_app(self):
        self._quitting = True
        self.close()

    def _confirm_quit(self) -> bool:
        if self.runner.running:
            r = QMessageBox.question(self, APP_NAME, "A workflow is running. Stop it and quit?")
            if r != QMessageBox.Yes:
                return False
            self.runner.stop()
        return self._resolve_dirty()

    def _resolve_dirty(self) -> bool:
        dirty = [e for e in self.editors.values() if e.dirty]
        if not dirty:
            return True
        if self.settings.get("autosave", True):
            for e in dirty:
                self._save_editor(e)
            return True
        r = QMessageBox.question(self, APP_NAME, f"Save changes to {len(dirty)} workflow(s)?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            for e in dirty:
                self._save_editor(e)
        return True

    def _remember_geometry(self):
        self.settings["window_geometry"] = bytes(self.saveGeometry().toBase64()).decode()

    def _shutdown(self):
        self._remember_geometry()
        self.settings["open_tabs"] = [self.doc_tabs.tabData(i) for i in range(self.doc_tabs.count())]
        self.settings.save()
        if self.tray:
            self.tray.hide()
        if self.runner.running:
            self.runner.stop()
            if self.runner.worker:
                self.runner.worker.wait(3000)

    def _save_all_quietly(self):
        if self.settings.get("autosave", True):
            for e in self.editors.values():
                if e.dirty:
                    self._save_editor(e)
        self._remember_geometry()
        self.settings["open_tabs"] = [self.doc_tabs.tabData(i) for i in range(self.doc_tabs.count())]
        self.settings.save()

    # ============================================================= responsive
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._responsive()

    def _responsive(self):
        """Adapt density to the window's logical size (resolution / Windows scaling)."""
        w, h = self.width(), self.height()
        self.sidebar.set_compact(w < 1400)
        level = 0 if w >= 1520 else 1 if w >= 1320 else 2 if w >= 1060 else 3
        self.titlebar.set_density(level, h >= 820)
        self.bottom.card.set_compact(w < 1320)
        self.bottom.setMinimumHeight(150 if h >= 760 else 120)
        if not self._split_user:
            # Keep the canvas dominant: the log panel gets about a quarter of the height.
            total = sum(self.v_split.sizes()) or h
            need = max(self.bottom.minimumHeight(), self.bottom.minimumSizeHint().height())
            bottom = max(need, min(260, int(total * 0.27)))
            if abs(self.v_split.sizes()[-1] - bottom) > 6:
                self.v_split.blockSignals(True)
                self.v_split.setSizes([total - bottom, bottom])
                self.v_split.blockSignals(False)
        show_list = self._list_user_choice if self._list_user_choice is not None else w >= 1180
        if self.wlist.isVisible() != show_list or not hasattr(self, "_list_applied"):
            self._list_applied = True
            self.wlist.setVisible(show_list)
            self.list_toggle.setChecked(show_list)
        self.wlist.setMinimumWidth(210 if w < 1400 else 240)

    def _toggle_list(self):
        self._list_user_choice = self.list_toggle.isChecked()
        self._responsive()

    def restore_geometry(self, screen_avail):
        """Restore the last window geometry if it is still on a connected screen."""
        from PyQt5.QtCore import QByteArray
        from PyQt5.QtGui import QGuiApplication
        raw = self.settings.get("window_geometry")
        if raw:
            try:
                self.restoreGeometry(QByteArray.fromBase64(raw.encode()))
                fg = self.frameGeometry()
                if any(s.availableGeometry().intersects(fg) for s in QGuiApplication.screens()):
                    avail = QGuiApplication.screenAt(fg.center()) or QGuiApplication.primaryScreen()
                    a = avail.availableGeometry()
                    if fg.width() > a.width() or fg.height() > a.height():
                        self.resize(min(fg.width(), a.width()), min(fg.height(), a.height()))
                        self.move(a.topLeft())
                    return
            except Exception:
                pass
        a = screen_avail
        w, h = min(1560, int(a.width() * 0.94)), min(980, int(a.height() * 0.94))
        self.resize(max(w, min(900, a.width())), max(h, min(560, a.height())))
        self.move(a.x() + (a.width() - self.width()) // 2, a.y() + (a.height() - self.height()) // 2)
        if a.width() < 1100 or a.height() < 700:
            self.setWindowState(self.windowState() | Qt.WindowMaximized)

    # ============================================================= navigation
    def navigate(self, key: str):
        self.sidebar.select(key)
        self.sidebar.refresh_icons()
        idx = PAGES.index(key) if key in PAGES else 0
        self.pages.setCurrentIndex(idx)
        if key == "schedules":
            self.schedules_page.refresh(startup.is_registered())
        elif key == "logs":
            self.logs_page.refresh()
        elif key == "settings":
            self.settings_page.sync_mode()

    def _view_details(self, run_id: str):
        self.navigate("logs")
        self.logs_page.refresh(select_run=run_id)

    # ============================================================== workflows
    def refresh_workflows(self):
        self.wlist.set_data(self.repo.list(), self.settings.get("groups", []))
        self.wlist.set_current(self._current_id())

    def _current_id(self) -> Optional[str]:
        i = self.doc_tabs.currentIndex()
        return self.doc_tabs.tabData(i) if i >= 0 else None

    def current_editor(self) -> Optional[WorkflowEditor]:
        wid = self._current_id()
        return self.editors.get(wid) if wid else None

    def _ed(self, fn):
        e = self.current_editor()
        if e and self.pages.currentIndex() == 0:
            fn(e)

    def open_workflow(self, wf_id: str):
        self.navigate("workflows")
        if wf_id in self.editors:
            for i in range(self.doc_tabs.count()):
                if self.doc_tabs.tabData(i) == wf_id:
                    self.doc_tabs.setCurrentIndex(i)
            return
        wf = self.repo.get(wf_id)
        if wf is None:
            return
        ed = WorkflowEditor(wf, self.settings)
        self.editors[wf.id] = ed
        ed.node_selected.connect(lambda nid, e=ed: self._node_selected(e, nid))
        ed.changed.connect(lambda reason, e=ed: self._editor_changed(e, reason))
        ed.dirty_changed.connect(lambda d, e=ed: self._update_tab(e))
        ed.node_menu.connect(lambda nid, pos, e=ed: self._node_menu(e, nid, pos))
        ed.edge_menu.connect(lambda eid, pos, e=ed: self._edge_menu(e, eid, pos))
        ed.rename_node.connect(lambda nid, e=ed: self._rename_node(e, nid))
        ed.connect_empty.connect(lambda s, p, sp, scr, e=ed: self._connect_empty(e, s, p, sp, scr))
        ed.image_dropped.connect(lambda f, pos, e=ed: self._image_dropped(e, f, pos))
        self.editor_stack.addWidget(ed)
        self.doc_tabs.blockSignals(True)
        i = self.doc_tabs.addTab(wf.name)
        self.doc_tabs.setTabData(i, wf.id)
        self.doc_tabs.setTabIcon(i, self._tab_dot())
        self.doc_tabs.setTabToolTip(i, wf.description or wf.name)
        self.doc_tabs.setCurrentIndex(i)
        self.doc_tabs.blockSignals(False)
        self._tab_changed(i)

    def _tab_dot(self, dirty=False):
        from PyQt5.QtGui import QIcon, QPainter, QPixmap, QColor
        pal = theme.palette()
        pm = QPixmap(20, 20)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal.warning if dirty else pal.accent))
        p.drawEllipse(4, 4, 12, 12)
        p.end()
        pm.setDevicePixelRatio(2)
        return QIcon(pm)

    def _update_tab(self, ed: WorkflowEditor):
        for i in range(self.doc_tabs.count()):
            if self.doc_tabs.tabData(i) == ed.workflow.id:
                self.doc_tabs.setTabText(i, ed.workflow.name)
                self.doc_tabs.setTabIcon(i, self._tab_dot(ed.dirty and not self.settings.get("autosave", True)))

    def _update_empty(self):
        if not self.editors:
            self.editor_stack.setCurrentWidget(self.empty)
            self.inspector.show_workflow(None)
            self.bottom.set_workflow(None)

    def _tab_changed(self, i):
        wid = self.doc_tabs.tabData(i) if i >= 0 else None
        ed = self.editors.get(wid)
        if ed:
            self.editor_stack.setCurrentWidget(ed)
            sel = ed.scene.selected_node_ids()
            if len(sel) == 1:
                self.inspector.show_node(ed.workflow, sel[0])
            else:
                self.inspector.show_workflow(ed.workflow, self.settings.get("groups", []))
            self.bottom.set_workflow(wid)
        self.wlist.set_current(wid)
        self._update_empty()

    def close_tab(self, i):
        wid = self.doc_tabs.tabData(i)
        ed = self.editors.get(wid)
        if ed and ed.dirty:
            if self.settings.get("autosave", True):
                self._save_editor(ed)
            else:
                r = QMessageBox.question(self, APP_NAME, f"Save changes to “{ed.workflow.name}”?",
                                         QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
                if r == QMessageBox.Cancel:
                    return
                if r == QMessageBox.Save:
                    self._save_editor(ed)
        self.doc_tabs.removeTab(i)
        if ed:
            self.editor_stack.removeWidget(ed)
            ed.deleteLater()
            self.editors.pop(wid, None)
        self._update_empty()

    def _close_tab_for(self, wf_id):
        for i in range(self.doc_tabs.count()):
            if self.doc_tabs.tabData(i) == wf_id:
                ed = self.editors.get(wf_id)
                if ed:
                    ed.dirty = False
                self.close_tab(i)
                return

    def new_workflow(self):
        wf = new_workflow(self.repo.unique_name("Untitled Workflow"))
        self.repo.save(wf)
        self.refresh_workflows()
        self.open_workflow(wf.id)
        self.inspector.title.setFocus()
        self.inspector.title.selectAll()

    def _save_editor(self, ed: WorkflowEditor):
        try:
            self.repo.save(ed.workflow)
            ed.set_dirty(False)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Could not save workflow:\n{e}")

    def save_current(self):
        ed = self.current_editor()
        if ed:
            self._save_editor(ed)
            self.refresh_workflows()
            self._toast("Saved")

    def _autosave(self):
        for ed in self.editors.values():
            if ed.dirty:
                self._save_editor(ed)
        self.refresh_workflows()

    def _editor_changed(self, ed, reason):
        if reason == "undo":
            sel = ed.scene.selected_node_ids()
            if len(sel) == 1:
                self.inspector.show_node(ed.workflow, sel[0])
            else:
                self.inspector.show_workflow(ed.workflow, self.settings.get("groups", []))
            self._update_tab(ed)
        if self.settings.get("autosave", True):
            self.autosave.start()

    def _meta_changed(self):
        ed = self.current_editor()
        if ed:
            ed._on_change("meta")
            self._update_tab(ed)

    def rename_workflow(self, wf_id):
        wf = self._live(wf_id)
        if not wf:
            return
        name, ok = QInputDialog.getText(self, "Rename workflow", "Name:", text=wf.name)
        if ok and name.strip():
            wf.name = name.strip()
            self._persist(wf)

    def _live(self, wf_id) -> Optional[Workflow]:
        """The workflow object being edited (if open) or a fresh copy from disk."""
        if wf_id in self.editors:
            return self.editors[wf_id].workflow
        return self.repo.get(wf_id)

    def _persist(self, wf: Workflow):
        self.repo.save(wf)
        ed = self.editors.get(wf.id)
        if ed:
            ed.set_dirty(False)
            self._update_tab(ed)
            if self._current_id() == wf.id and not ed.scene.selected_node_ids():
                self.inspector.show_workflow(wf, self.settings.get("groups", []))
        self.refresh_workflows()

    def duplicate_workflow(self, wf_id):
        if wf_id in self.editors and self.editors[wf_id].dirty:
            self._save_editor(self.editors[wf_id])
        wf = self.repo.duplicate(wf_id)
        if wf:
            self.refresh_workflows()
            self.open_workflow(wf.id)

    def delete_workflow(self, wf_id):
        wf = self.repo.get(wf_id)
        if not wf:
            return
        n_sched = len(self.store.for_workflow(wf_id))
        extra = f"\n\nIts {n_sched} schedule(s) will also be removed." if n_sched else ""
        r = QMessageBox.question(self, "Delete workflow", f"Delete “{wf.name}”? This cannot be undone.{extra}")
        if r != QMessageBox.Yes:
            return
        self._close_tab_for(wf_id)
        self.repo.delete(wf_id)
        if n_sched:
            self.store.remove_workflow(wf_id)
            self.sync_startup_registration()
        self.refresh_workflows()

    def set_workflow_enabled(self, wf_id, on):
        def apply():
            wf = self._live(wf_id)
            if wf:
                wf.enabled = on
                self._persist(wf)
        QTimer.singleShot(0, apply)      # the list is rebuilt; let the toggle's signal finish first

    def set_workflow_group(self, wf_id, group):
        wf = self._live(wf_id)
        if wf:
            wf.group = group
            self._persist(wf)

    def new_group(self):
        name, ok = QInputDialog.getText(self, "New group", "Group name:")
        name = name.strip()
        if ok and name:
            groups = list(self.settings.get("groups", []))
            if name not in groups:
                groups.append(name)
                self.settings["groups"] = groups
                self.settings.save()
            self.refresh_workflows()

    def rename_group(self, old, _):
        name, ok = QInputDialog.getText(self, "Rename group", "Group name:", text=old)
        name = name.strip()
        if not ok or not name or name == old:
            return
        self.settings["groups"] = [name if g == old else g for g in self.settings.get("groups", [])]
        if name not in self.settings["groups"]:
            self.settings["groups"].append(name)
        self.settings.save()
        for wf in self.repo.list():
            if wf.group == old:
                live = self._live(wf.id)
                live.group = name
                self.repo.save(live)
        self.refresh_workflows()

    def delete_group(self, g):
        self.settings["groups"] = [x for x in self.settings.get("groups", []) if x != g]
        self.settings.save()
        for wf in self.repo.list():
            if wf.group == g:
                live = self._live(wf.id)
                live.group = ""
                self.repo.save(live)
        self.refresh_workflows()

    def _open_menu(self):
        pal = theme.palette()
        m = QMenu(self)
        for wf in self.repo.list():
            m.addAction(icons.icon("workflow", pal.text_muted), (f"{wf.group} / " if wf.group else "") + wf.name,
                        lambda wid=wf.id: self.open_workflow(wid))
        if not self.repo.list():
            a = m.addAction("No saved workflows")
            a.setEnabled(False)
        m.addSeparator()
        m.addAction(icons.icon("import", pal.text_muted), "Import from file…", self.import_workflow)
        b = self.titlebar.b_open
        m.exec_(b.mapToGlobal(b.rect().bottomLeft()))
        m.deleteLater()

    def export_workflow(self, wf_id):
        if not wf_id:
            return
        wf = self._live(wf_id)
        name = "".join(c if c.isalnum() or c in " -_" else "_" for c in wf.name).strip() or "workflow"
        f, _ = QFileDialog.getSaveFileName(self, "Export workflow", f"{name}{storage.EXPORT_EXT}",
                                           f"AutoPilot workflow (*{storage.EXPORT_EXT});;JSON (*.json)")
        if f:
            try:
                self.repo.export(wf, f)
                self._toast("Exported with its images")
            except Exception as e:
                QMessageBox.critical(self, "Export", f"Export failed:\n{e}")

    def import_workflow(self):
        f, _ = QFileDialog.getOpenFileName(self, "Import workflow", "",
                                           f"AutoPilot workflow (*{storage.EXPORT_EXT} *.json)")
        if not f:
            return
        try:
            wf = self.repo.import_file(f)
        except Exception as e:
            QMessageBox.critical(self, "Import", f"Could not import this file:\n{e}")
            return
        self.refresh_workflows()
        self.open_workflow(wf.id)

    # =================================================================== nodes
    def _node_selected(self, ed, nid):
        if ed is not self.current_editor():
            return
        if nid:
            self.inspector.show_node(ed.workflow, nid)
        else:
            self.inspector.show_workflow(ed.workflow, self.settings.get("groups", []))

    def _node_changed(self, nid):
        ed = self.current_editor()
        if ed:
            ed.node_params_changed(nid)

    def _close_inspector(self):
        ed = self.current_editor()
        if ed:
            ed.scene.clearSelection()

    def _rename_node(self, ed, nid):
        n = ed.workflow.nodes.get(nid)
        if not n:
            return
        name, ok = QInputDialog.getText(self, "Rename step", "Step name:", text=n.title)
        if ok:
            n.title = name.strip() or get_action(n.type).name
            ed.node_params_changed(nid)
            self.inspector.show_node(ed.workflow, nid)

    def _node_menu(self, ed, nid, pos):
        n = ed.workflow.nodes.get(nid)
        if not n:
            return
        cls = get_action(n.type)
        pal = theme.palette()
        m = QMenu(self)
        if cls.testable:
            m.addAction(icons.icon("flask", pal.accent), "Test this step", lambda: self.test_node(nid))
        m.addAction(icons.icon("edit", pal.text_muted), "Rename…", lambda: self._rename_node(ed, nid))
        if n.type != "start":
            m.addAction(icons.icon("eye", pal.text_muted), "Disable step" if n.enabled else "Enable step",
                        lambda: self._toggle_node(ed, nid))
            m.addAction(icons.icon("copy", pal.text_muted), "Duplicate", lambda: ed.scene.duplicate_nodes([nid]))
        if cls.outputs:
            sub = actions_menu(m, lambda t: (ed.scene.select_node(nid), ed.add_after_selected(t)))
            sub.setTitle("Insert step after")
            sub.setIcon(icons.icon("plus", pal.text_muted))
            m.addMenu(sub)
            if any(e.source == nid for e in ed.workflow.edges):
                m.addAction(icons.icon("link", pal.text_muted), "Disconnect outputs",
                            lambda: [ed.scene.delete_edge(e.id) for e in list(ed.workflow.edges) if e.source == nid])
        if n.type != "start":
            m.addSeparator()
            m.addAction(icons.icon("trash", pal.danger), "Delete step", lambda: ed.scene.delete_nodes([nid]))
        m.exec_(pos)
        m.deleteLater()

    def _toggle_node(self, ed, nid):
        n = ed.workflow.nodes[nid]
        n.enabled = not n.enabled
        ed.node_params_changed(nid)
        self.inspector.show_node(ed.workflow, nid)

    def _edge_menu(self, ed, eid, pos):
        m = QMenu(self)
        m.addAction(icons.icon("trash", theme.palette().danger), "Delete connection", lambda: ed.scene.delete_edge(eid))
        m.exec_(pos)
        m.deleteLater()

    def _connect_empty(self, ed, src, port, scene_pos, screen_pos):
        def create(t):
            nid = ed.scene.add_node(t, pos=QPointF(scene_pos.x(), scene_pos.y() + 30))
            if nid:
                ed.scene.connect_nodes(src, port, nid)
        m = actions_menu(self, create)
        m.exec_(screen_pos)
        m.deleteLater()

    def _image_dropped(self, ed, path, pos):
        name = storage.import_asset_file(path)
        nid = ed.scene.add_node("find_widget", pos=pos, params={"image": name})
        if nid:
            self.inspector.show_node(ed.workflow, nid)

    def paste(self):
        """Ctrl+V: image → current step's image field, else a new Find Widget step."""
        if self.pages.currentIndex() != 0:
            return
        ed = self.current_editor()
        if not ed or not capture.clipboard_has_image():
            return
        if self.inspector.node is not None and self.inspector.has_paste_target():
            self.inspector.paste_image()
            return
        name = capture.clipboard_image_asset()
        if not name:
            return
        nid = ed.add_after_selected("find_widget", params={"image": name, "mode": "click"})
        if nid:
            ed.scene.select_node(nid)
            self._toast("Screenshot pasted as a new Find Widget step")

    # ===================================================================== runs
    def _run_clicked(self):
        if self.runner.running:
            self.stop_run()
        else:
            self.run_current()

    def run_current(self):
        ed = self.current_editor()
        if not ed:
            return
        self._save_editor(ed)
        self.run_workflow(ed.workflow.id)

    def run_workflow(self, wf_id):
        if wf_id in self.editors and self.editors[wf_id].dirty:
            self._save_editor(self.editors[wf_id])
        wf = self.repo.get(wf_id)
        if not wf:
            return
        if not self.runner.run(wf, "manual"):
            self._toast(f"Queued “{wf.name}” - it will run after the current workflow")

    def test_node(self, nid):
        ed = self.current_editor()
        if not ed:
            return
        self.runner.run(ed.workflow, "test", node=nid)

    def stop_run(self):
        self.runner.stop()

    def pause_toggle(self):
        if not self.runner.running:
            return
        if self.runner.paused:
            self.runner.resume()
        else:
            self.runner.pause()
        self.bottom.card.set_running(True, self.runner.paused)
        self._set_header_status()

    def _run_started(self, wf):
        self.bottom.log.model_.clear()
        self.bottom.tabs.setCurrentIndex(0)
        if self.bottom.collapsed:
            self.bottom._collapse()
        ed = self.editors.get(wf.id)
        if ed:
            ed.scene.clear_states()
        self.bottom.card.set_running(True)
        self.bottom.card.set_status("Running")
        self.bottom.card.set_summary(None, None, None)
        self.wlist.set_running(wf.id)
        self._set_header_status()
        if self.settings.get("minimize_during_run") and self.isVisible():
            self._restore_after_run = True
            self.showMinimized()

    def _run_node_state(self, wf_id, nid, state):
        ed = self.editors.get(wf_id)
        if ed:
            ed.scene.set_node_state(nid, state)

    def _run_status(self, status):
        self.bottom.card.set_status(status)
        self._set_header_status()

    def _run_finished(self, s):
        self.bottom.last_run_id = s.run_id
        self.bottom.card.set_running(False)
        self.bottom.card.set_status(s.status)
        self.bottom.card.set_summary(s.duration, s.actions, s.errors, s.retries)
        if s.status == "Failed" and not s.errors:
            self.bottom.card.l_err.setText("A step failed")
            set_icon(self.bottom.card.i_err, "x-circle", "danger", 17)
            self.bottom.card.l_err.setToolTip(s.message)
        self.wlist.set_running(None)
        ed = self.editors.get(s.workflow_id)
        if ed:
            ed.scene._timer.stop()
        self._set_header_status()
        self.bottom.refresh_history() if self.bottom.stack.currentIndex() == 1 else None
        if getattr(self, "_restore_after_run", False):
            self._restore_after_run = False
            self.show_window()
        if not self.isVisible() or self.isMinimized():
            self._notify(f"{s.workflow_name}: {s.status}", s.message or f"Finished in {s.duration:.1f}s")
        if self.pages.currentIndex() == PAGES.index("logs"):
            self.logs_page.refresh()

    def _set_header_status(self):
        tb = self.titlebar
        if self.runner.running:
            paused = self.runner.paused
            tb.dot.set_color("warning" if paused else "accent")
            q = len(self.runner.queue)
            tb.status.setText(("Paused" if paused else "Running") + (f" · {q} queued" if q else ""))
            tb.b_run.setText("Stop")
            tb.b_run.setProperty("variant", "danger")
            set_icon(tb.b_run, "stop", "#FFFFFF", 16)
            tb.b_pause.setVisible(True)
            set_icon(tb.b_pause, "play" if paused else "pause", "chrome_text", 16)
            tb.b_pause.setToolTip("Resume (F6)" if paused else "Pause (F6)")
        else:
            tb.dot.set_color("success")
            tb.status.setText("Ready")
            tb.b_run.setText("Run")
            tb.b_run.setProperty("variant", "primary")
            set_icon(tb.b_run, "play", "#FFFFFF", 16)
            tb.b_pause.setVisible(False)
        tb.b_run.style().unpolish(tb.b_run)
        tb.b_run.style().polish(tb.b_run)

    def _notify(self, title, msg):
        if self.tray and (not self.isVisible() or self.isMinimized()):
            self.tray.showMessage(title, msg, QSystemTrayIcon.Information, 4000)

    def _toast(self, text: str):
        self.bottom.log.append({"t": time.time(), "level": "info", "msg": text, "node": None})

    # ================================================================ schedules
    def new_schedule(self, wf_id: str = ""):
        wfs = self.repo.list()
        if not wfs:
            QMessageBox.information(self, "Schedule", "Create a workflow first.")
            return
        dlg = ScheduleDialog(self, wfs, None, wf_id or (self._current_id() or ""))
        accepted = dlg.exec_()
        result = dlg.result_schedule() if accepted else None
        dlg.deleteLater()
        if result is not None:
            self.store.upsert(result)
            self._schedules_changed()

    def edit_schedule(self, sid: str):
        s = self.store.get(sid)
        if not s:
            return
        dlg = ScheduleDialog(self, self.repo.list(), s)
        accepted = dlg.exec_()
        result = dlg.result_schedule() if accepted else None
        dlg.deleteLater()
        if result is not None:
            self.store.upsert(result)
            self._schedules_changed()

    def delete_schedule(self, sid: str):
        s = self.store.get(sid)
        if s and QMessageBox.question(self, "Delete schedule", f"Delete “{s.name or sched.describe(s)}”?") == QMessageBox.Yes:
            self.store.delete(sid)
            self._schedules_changed()

    def toggle_schedule(self, sid: str, on: bool):
        s = self.store.get(sid)
        if s:
            s.enabled = on
            self.store.save()
            self._schedules_changed(refresh_tables=False)

    def _run_schedule_now(self, sid: str):
        s = self.store.get(sid)
        if s:
            self.run_workflow(s.workflow_id)

    def _schedules_changed(self, refresh_tables: bool = True):
        self.sync_startup_registration()
        if refresh_tables:
            self.schedules_page.refresh(startup.is_registered())
            self.bottom.refresh_schedules()

    def sync_startup_registration(self):
        need = bool(self.settings.get("launch_at_login")) or self.store.has_startup()
        try:
            if need != startup.is_registered():
                startup.set_registered(need)
            elif need:
                startup.set_registered(True)     # refresh the command line (python path may change)
        except Exception:
            pass

    def _clear_history(self):
        if QMessageBox.question(self, "Clear history", "Delete all execution history?") == QMessageBox.Yes:
            self.history.clear()
            self.logs_page.refresh()
            self.bottom.refresh_history()

    # ================================================================= settings
    def on_setting(self, key, value):
        self.settings[key] = value
        self.settings.save()
        if key in ("mode", "theme"):
            theme.manager().set(self.settings.get("theme"), self.settings.get("mode"))
        elif key == "launch_at_login":
            self.sync_startup_registration()
        elif key in ("show_grid",):
            for ed in self.editors.values():
                ed.scene.update()
        elif key == "autosave":
            for ed in self.editors.values():
                self._update_tab(ed)

    def _theme_changed(self, pal):
        app = QApplication.instance()
        app.setStyleSheet(theme.stylesheet(pal))
        widgets.refresh_icons()
        self.sidebar.mode.set_mode(pal.mode)
        self.sidebar.theme.blockSignals(True)
        self.sidebar.theme.setCurrentIndex(max(0, self.sidebar.theme.findData(pal.name)))
        self.sidebar.theme.blockSignals(False)
        self.sidebar.refresh_icons()
        self.titlebar.apply_theme()
        self.inspector.apply_theme()
        self.wlist.apply_theme()
        self.about_page.apply_theme()
        self.settings_page.sync_mode()
        self._set_header_status()
        for ed in self.editors.values():
            ed.apply_theme()
            self._update_tab(ed)
        ed = self.current_editor()
        if ed:
            sel = ed.scene.selected_node_ids()
            if len(sel) == 1:
                self.inspector.show_node(ed.workflow, sel[0])
            else:
                self.inspector.show_workflow(ed.workflow, self.settings.get("groups", []))
        self.setWindowIcon(icons.app_icon(pal.accent))
        if self.tray:
            self.tray.setIcon(icons.app_icon(pal.accent))
        self.centralWidget().update()
