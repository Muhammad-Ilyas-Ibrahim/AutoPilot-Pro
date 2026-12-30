"""Shared test setup.

Everything here runs before the application package is imported, so the app
never touches the real %APPDATA%\\AutoPilotPro folder, the Windows registry,
the mouse/keyboard, a browser or Discord.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Isolated data folder for the whole session (paths are resolved at import time).
_DATA = tempfile.mkdtemp(prefix="autopilot-tests-")
os.environ["AUTOPILOT_DATA_DIR"] = _DATA
# UI tests render off-screen: no windows pop up and it works on CI runners.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from autopilot import actions  # noqa: E402,F401  (registers every action)
from autopilot import paths  # noqa: E402
from autopilot.services import startup  # noqa: E402

paths.ensure_dirs()

# Never write the Run key from tests.
_registered = {"value": False}
startup.real_functions = (startup.is_registered, startup.set_registered)   # for test_services
startup.is_registered = lambda: _registered["value"]
startup.set_registered = lambda enabled: _registered.__setitem__("value", bool(enabled))


def pytest_collection_modifyitems(config, items):
    """Tests marked ``screen`` read the real desktop; skip them on CI / headless runs."""
    if os.environ.get("CI") or os.environ.get("AUTOPILOT_SKIP_SCREEN"):
        skip = pytest.mark.skip(reason="needs a real desktop session")
        for item in items:
            if "screen" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return Path(_DATA)


@pytest.fixture
def repo(tmp_path):
    from autopilot.services import storage
    return storage.WorkflowRepository(tmp_path / "workflows")


@pytest.fixture(scope="session")
def qapp():
    from PyQt5.QtCore import Qt
    from PyQt5.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication.instance() or QApplication([])
    from autopilot.ui import theme
    theme.manager().set("Blue Aura", "light")
    app.setFont(theme.font())
    app.setStyleSheet(theme.stylesheet(theme.palette()))
    yield app


class Recorder:
    """Engine listener that keeps everything it is told."""

    def __init__(self):
        self.logs, self.states, self.statuses = [], [], []

    def on_log(self, e):
        self.logs.append((e["level"], e["msg"]))

    def on_node_state(self, node_id, state):
        self.states.append((node_id, state))

    def on_status(self, status):
        self.statuses.append(status)

    def messages(self, level=None):
        return [m for lvl, m in self.logs if level is None or lvl == level]


@pytest.fixture
def recorder():
    return Recorder()


def build(*specs):
    """build(("start", {}), ("set_var", {...}), ...) -> (workflow, [node ids])"""
    from autopilot.core.workflow import Node, Workflow, new_id
    wf = Workflow(name="test")
    ids = []
    for type_id, params in specs:
        n = wf.add_node(Node(id=new_id("n_"), type=type_id, title=type_id, params=dict(params)))
        ids.append(n.id)
    return wf, ids


def chain(wf, ids, ports=None):
    """Connect ids in order using each node's default port."""
    from autopilot.core.action import get_action
    for i, (a, b) in enumerate(zip(ids, ids[1:])):
        port = (ports or {}).get(i) or get_action(wf.nodes[a].type).success_port
        wf.connect(a, port, b)


def run(wf, recorder=None, repo=None, settings=None):
    from autopilot.core.engine import WorkflowEngine
    rec = recorder or Recorder()
    s = WorkflowEngine(wf, {"step_delay": 0, **(settings or {})}, rec, repo=repo).run()
    return s, rec
