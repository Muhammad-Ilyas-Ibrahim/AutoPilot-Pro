"""AutoPilot Pro - entry point.

    python main.py                 open the app
    python main.py --startup       start minimised in the tray and fire startup schedules
    python main.py --run "Name"    run one workflow headless (no window) and exit
    python main.py --self-test     load the native libraries (OpenCV, NumPy, Qt) and exit (used by CI)
"""
from __future__ import annotations

import argparse
import os
import sys

if not getattr(sys, "frozen", False):
    # Source runs only. In the macOS .app this would put Contents/Frameworks first on sys.path, ahead of the
    # Contents/Resources/cv2 folder OpenCV's loader adds, and "import cv2" would then find itself and fail.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from autopilot import APP_ID, APP_NAME, compat, paths  # noqa: E402


def check_mac_permissions(win, settings) -> None:
    """macOS blocks mouse/keyboard control and screen capture until the user allows them."""
    missing = compat.mac_missing_permissions()
    if not missing or settings.get("mac_skip_permission_check"):
        return
    from PyQt5.QtCore import QUrl
    from PyQt5.QtGui import QDesktopServices
    from PyQt5.QtWidgets import QMessageBox

    if "Screen Recording" in missing:
        compat.mac_request_screen_recording()   # adds AutoPilot Pro to the list in System Settings
    box = QMessageBox(win)
    box.setIcon(QMessageBox.Information)
    box.setWindowTitle(f"{APP_NAME} needs permission")
    box.setText(f"To automate your Mac, {APP_NAME} needs: <b>{' and '.join(missing)}</b>.")
    box.setInformativeText(
        "Open System Settings → Privacy & Security, switch AutoPilot Pro on under "
        + " and ".join(missing) + ", then quit and reopen AutoPilot Pro.\n\n"
        "Accessibility lets it move the mouse and type; Screen Recording lets it find widgets on screen.")
    open_btn = box.addButton("Open System Settings", QMessageBox.AcceptRole)
    box.addButton("Later", QMessageBox.RejectRole)
    never = box.addButton("Don't remind me", QMessageBox.DestructiveRole)
    box.exec_()
    if box.clickedButton() is open_btn:
        QDesktopServices.openUrl(QUrl(compat.MAC_PRIVACY_PANES[missing[0]]))
    elif box.clickedButton() is never:
        settings["mac_skip_permission_check"] = True
        settings.save()


def self_test() -> int:
    """Check that the bundled native libraries load and work; a packaging mistake shows up here."""
    import cv2
    import numpy as np
    from PyQt5.QtCore import QT_VERSION_STR

    hay = np.zeros((60, 60), np.uint8)
    hay[20:30, 35:45] = 255
    res = cv2.matchTemplate(hay, hay[15:35, 30:50].copy(), cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(res)
    ok = loc == (30, 15) and score > 0.99
    print(f"opencv {cv2.__version__}, numpy {np.__version__}, Qt {QT_VERSION_STR}: "
          f"{'ok' if ok else f'template match wrong ({loc}, {score:.3f})'}", flush=True)
    return 0 if ok else 1


def run_headless(ref: str) -> int:
    from autopilot import actions  # noqa: F401
    from autopilot.core.engine import COMPLETED, WorkflowEngine
    from autopilot.services import storage, vision

    vision.ensure_dpi_awareness()
    paths.ensure_dirs()
    if sys.stdout is None and sys.platform == "win32":
        # The packaged exe has no console of its own: print into the terminal that started it.
        try:
            import ctypes
            if ctypes.windll.kernel32.AttachConsole(-1):
                sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    settings = storage.Settings()
    repo = storage.WorkflowRepository()
    history = storage.RunHistory(limit=settings.get("history_limit", 300))
    wf = repo.get(ref)
    if wf is None:
        print(f"Workflow not found: {ref}")
        return 2

    class Printer:
        def on_log(self, e):
            import datetime as dt
            print(f"{dt.datetime.fromtimestamp(e['t']):%H:%M:%S}  {e['level']:<8} {e['msg']}", flush=True)

        def on_node_state(self, *a): ...
        def on_status(self, *a): ...

    summary = WorkflowEngine(wf, dict(settings), Printer(), repo, trigger="command line").run()
    history.append(summary.to_dict())
    return 0 if summary.status == COMPLETED else 1


def main() -> int:
    ap = argparse.ArgumentParser(prog=APP_NAME)
    ap.add_argument("--startup", action="store_true", help="launched by the system at login")
    ap.add_argument("--run", metavar="WORKFLOW", help="run a workflow (name or id) without the UI")
    ap.add_argument("--self-test", action="store_true", help="check the native libraries load, then exit")
    args, _ = ap.parse_known_args()
    if args.self_test:
        return self_test()
    if args.run:
        return run_headless(args.run)

    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass

    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    QApplication.setAttribute(Qt.AA_DisableWindowContextHelpButton, True)
    app = QApplication(sys.argv)
    from autopilot.ui import icons as _icons
    # Render icons sharp on the densest attached monitor (e.g. 250 % scaling).
    _icons.DPR = max([2.0] + [float(s.devicePixelRatio()) * 1.0 for s in app.screens()])
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ID)
    app.setQuitOnLastWindowClosed(False)

    # ---- single instance: a second launch just brings the first one forward
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket
    import zlib
    # One instance per user *and* data folder (portable copies can run side by side).
    key = f"{APP_ID}-{os.environ.get('USERNAME') or os.environ.get('USER', 'user')}-{zlib.crc32(str(paths.DATA_DIR).lower().encode()):08x}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(300):
        sock.write(b"startup" if args.startup else b"show")
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.listen(key)

    paths.ensure_dirs()
    from autopilot import actions  # noqa: F401  (registers all actions)
    from autopilot import samples
    from autopilot.services import scheduler as sched
    from autopilot.services import storage
    from autopilot.ui import theme
    from autopilot.ui.main_window import MainWindow

    settings = storage.Settings()
    repo = storage.WorkflowRepository()
    store = sched.ScheduleStore()
    history = storage.RunHistory(limit=settings.get("history_limit", 300))
    samples.install(repo, store, settings)
    repo.reload()

    theme.manager().set(settings.get("theme", "Blue Aura"), settings.get("mode", "light"))
    app.setFont(theme.font())
    app.setStyleSheet(theme.stylesheet(theme.palette()))

    win = MainWindow(settings, repo, store, history, startup_launch=args.startup)

    def on_connection():
        c = server.nextPendingConnection()
        if c is None:
            return
        c.waitForReadyRead(300)
        msg = bytes(c.readAll()).decode(errors="ignore")
        if msg != "startup":
            win.show_window()
    server.newConnection.connect(on_connection)

    win.restore_geometry(app.primaryScreen().availableGeometry())
    if args.startup and win.tray is not None:
        pass  # stay in the tray; schedules run in the background
    else:
        win.show()
    if compat.IS_MAC:
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(1200, lambda: check_mac_permissions(win, settings))
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
