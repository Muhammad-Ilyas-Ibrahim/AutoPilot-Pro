"""User interface, rendered off-screen (QT_QPA_PLATFORM=offscreen)."""
import pytest
from PyQt5.QtCore import QPointF, QRect
from PyQt5.QtGui import QImage

from autopilot.core.action import all_actions
from autopilot.core.workflow import new_workflow
from autopilot.services import scheduler as sched
from autopilot.services import storage


@pytest.fixture
def app(qapp):
    return qapp


# --------------------------------------------------------------------- theme
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_every_theme_builds_a_stylesheet(app, mode):
    from autopilot.ui import theme
    for name in theme.ACCENTS:
        p = theme.build_palette(name, mode)
        assert p.mode == mode and p.accent.startswith("#")
        qss = theme.stylesheet(p)
        assert "QPushButton" in qss and "{p." not in qss


def test_icons_render(app):
    from autopilot.ui import icons
    for name in icons.ICONS:
        pm = icons.pixmap(name, "#336699", 18)
        assert not pm.isNull(), name
    pm = icons.pixmap("play", "#000", 20, dpr=3.0)
    assert pm.width() == 60 and pm.devicePixelRatio() == 3.0
    assert not icons.app_icon().isNull()


# -------------------------------------------------------------------- canvas
def test_scene_add_connect_duplicate_delete_layout(app):
    from autopilot.ui.canvas import FlowScene
    wf = new_workflow("Canvas")
    scene = FlowScene(wf, {"default_type_engine": "pydirectinput"})
    start = wf.start_node().id
    a = scene.add_node("type_text", after=start)
    from autopilot.services import input_control as ic
    # The default engine is applied where it exists; macOS keeps PyAutoGUI.
    assert wf.nodes[a].params["engine"] == ("pydirectinput" if ic.available("pydirectinput") else "pyautogui")
    assert wf.next_node(start, "next").id == a
    b = scene.add_node("wait", pos=QPointF(300, 300))
    scene.connect_nodes(a, "success", b)
    assert wf.next_node(a, "success").id == b
    before = len(wf.nodes)
    scene.duplicate_nodes([a, b])
    assert len(wf.nodes) == before + 2
    scene.auto_layout()
    ys = {n.type: n.y for n in wf.nodes.values()}
    assert ys["start"] < ys["type_text"]
    scene.delete_nodes([b])
    assert b not in wf.nodes and all(e.target != b for e in wf.edges)
    assert scene.add_node("no_such_action") is None


def test_every_action_renders_on_canvas_and_inspector(app):
    from autopilot.ui.canvas import FlowScene
    from autopilot.ui.inspector import Inspector
    wf = new_workflow("All")
    scene = FlowScene(wf, {})
    insp = Inspector(storage.WorkflowRepository(), {})
    insp.resize(380, 700)
    for cls in all_actions():
        if cls.type_id.startswith("_test"):
            continue
        nid = scene.add_node(cls.type_id) if cls.type_id != "start" else wf.start_node().id
        insp.show_node(wf, nid)
        assert insp.title.text()
        insp.show()
        app.processEvents()
    img = QImage(scene.itemsBoundingRect().size().toSize(), QImage.Format_ARGB32)
    assert not img.isNull()


# ------------------------------------------------------------------- dialogs
def test_schedule_dialog_fits_small_screens(app):
    from autopilot.ui.pages import ScheduleDialog
    from autopilot.ui import widgets
    wf = new_workflow("Sched")
    s = sched.Schedule(workflow_id=wf.id, kind="startup", days=[0, 1, 2, 3, 4], window_enabled=True)
    d = ScheduleDialog(None, [wf], s)
    avail = widgets.available_rect(d)
    assert d.width() <= avail.width() and d.height() <= avail.height()
    collected = d._collect()
    assert collected.kind == "startup" and collected.workflow_id == wf.id
    assert s is not collected            # dialog edits a copy


def test_capture_overlay_plan():
    from autopilot.ui.capture import overlay_plan
    screens = [("\\\\.\\DISPLAY1", QRect(0, 0, 1280, 720), True),      # 150 % of 1920x1080
               ("\\\\.\\DISPLAY2", QRect(1280, 0, 1920, 1080), False)]  # 100 %
    monitors = {"\\\\.\\DISPLAY1": (0, 0, 1920, 1080), "\\\\.\\DISPLAY2": (1920, 0, 1920, 1080)}
    plan = overlay_plan(screens, monitors, (0, 0), (3840, 1080))
    assert [p[1] for p in plan] == [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)]
    fallback = overlay_plan(screens, {}, (0, 0), (3840, 1080))
    assert len(fallback) == 1 and fallback[0][1] == (0, 0, 3840, 1080)


def test_capture_overlay_maps_to_physical_pixels(app):
    from autopilot.ui.capture import CaptureOverlay
    shot = QImage(3840, 1080, QImage.Format_RGB32)
    shot.fill(0)
    ov = CaptureOverlay("region", shot, (0, 0), QRect(1280, 0, 1280, 720), (1920, 0, 1920, 1080), False)
    results = []
    ov.finished.connect(results.append)
    ov._start, ov._end = ov._clamp(QPointF(100, 100).toPoint()), ov._clamp(QPointF(200, 150).toPoint())
    from PyQt5.QtCore import QEvent, Qt
    from PyQt5.QtGui import QMouseEvent
    ov.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(200, 150), Qt.LeftButton,
                                     Qt.NoButton, Qt.NoModifier))
    x, y, w, h = results[0]
    # 1280 logical px on that monitor are 1920 physical px: factor 1.5, offset by the monitor origin.
    assert (x, y) == (1920 + 150, 150) and abs(w - 150) <= 2 and abs(h - 75) <= 2
    ov.close()


# --------------------------------------------------------------- main window
@pytest.fixture
def window(app, tmp_path):
    from autopilot import samples
    from autopilot.ui.main_window import MainWindow
    settings = storage.Settings(tmp_path / "settings.json")
    repo = storage.WorkflowRepository(tmp_path / "wf")
    store = sched.ScheduleStore(tmp_path / "s.json")
    history = storage.RunHistory(tmp_path / "h")
    samples.install(repo, store, settings)
    repo.reload()
    win = MainWindow(settings, repo, store, history)
    win.show()
    app.processEvents()
    yield win
    win._quitting = True
    if getattr(win, "tray", None) is not None:
        win.tray.hide()
    win.close()
    win.deleteLater()
    _flush(app)                      # run the deferred delete so the window is really gone


@pytest.mark.parametrize("size", [(1920, 1040), (1366, 728), (1100, 660), (900, 560)])
def test_main_window_adapts_to_size(window, app, size):
    window.resize(*size)
    app.processEvents()
    w, h = window.width(), window.height()
    assert w >= 900 and h >= 560
    assert window.sidebar.width() == (68 if w < 1400 else 212)
    assert window.wlist.isVisible() == (w >= 1180)
    canvas_h = window.v_split.sizes()[0]
    assert canvas_h > window.v_split.sizes()[1], "canvas must stay the dominant area"
    window.grab()                                    # paints without errors


def test_main_window_pages_and_theme(window, app):
    for key in ("schedules", "logs", "settings", "about", "workflows"):
        window.navigate(key)
        app.processEvents()
    window.on_setting("mode", "dark")
    app.processEvents()
    from autopilot.ui import theme
    assert theme.palette().mode == "dark"
    window.on_setting("mode", "light")


def test_new_workflow_opens_tab(window, app):
    n = len(window.repo.list())
    window.new_workflow()
    app.processEvents()
    assert len(window.repo.list()) == n + 1
    assert window.current_editor() is not None


def _flush(app):
    """Do what the running event loop does: process events and deleteLater() deletions.

    Several passes: deleting a widget schedules PyQt's connection proxies for deletion in turn.
    """
    from PyQt5.QtCore import QCoreApplication, QEvent
    for _ in range(3):
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_no_menu_or_editor_leaks(window, app):
    """Long tray sessions: repeated menus, theme switches, tabs and runs must not pile up objects."""
    import gc
    from PyQt5.QtCore import QPoint, QTimer
    from PyQt5.QtWidgets import QApplication, QMenu
    from autopilot.ui.editor import WorkflowEditor

    def close_popup():
        w = QApplication.activePopupWidget()
        if w is not None:
            w.close()

    if getattr(window, "tray_menu", None) is None:
        window.tray_menu = QMenu()          # offscreen has no tray; test the menu it would have
    window.open_workflow(window.repo.list()[0].id)
    ed = window.current_editor()
    nid = next(iter(ed.scene.items_by_id))

    def cycle():
        window._fill_tray_menu()
        window.on_setting("mode", "dark")
        window.on_setting("mode", "light")
        QTimer.singleShot(10, close_popup)
        window._node_menu(ed, nid, QPoint(50, 50))
        _flush(app)

    cycle()
    before = (len(window.findChildren(QMenu)), len(window.tray_menu.findChildren(QMenu)))
    for _ in range(5):
        cycle()
    assert (len(window.findChildren(QMenu)), len(window.tray_menu.findChildren(QMenu))) == before

    ed = None                                # drop the test's own reference
    while window.doc_tabs.count():
        window.close_tab(0)
    _flush(app)
    gc.collect()
    editors_before = sum(isinstance(o, WorkflowEditor) for o in gc.get_objects())
    ids = [w.id for w in window.repo.list()]
    for _ in range(3):
        for wid in ids:
            window.open_workflow(wid)
        while window.doc_tabs.count():
            window.close_tab(0)
        _flush(app)
    gc.collect()
    assert sum(isinstance(o, WorkflowEditor) for o in gc.get_objects()) == editors_before


def test_undo_history_is_bounded(app):
    from autopilot.ui.editor import WorkflowEditor
    UNDO_LIMIT = 80                              # each entry is a full JSON copy of the workflow
    ed = WorkflowEditor(new_workflow("Undo"), {})
    start = ed.workflow.start_node().id
    for i in range(UNDO_LIMIT + 50):
        ed.workflow.nodes[start].note = f"edit {i}"
        ed._on_change("structure")
    assert len(ed._undo) == UNDO_LIMIT
    ed.undo()
    assert ed.workflow.nodes[ed.workflow.start_node().id].note == f"edit {UNDO_LIMIT + 48}"
    ed.deleteLater()
