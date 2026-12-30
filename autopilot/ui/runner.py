"""Qt bridge for the engine: background runs, queueing and the schedule timer."""
from __future__ import annotations

import datetime as dt
import time
from collections import deque
from typing import Deque, Optional, Tuple

from PyQt5.QtCore import QObject, QThread, QTimer, pyqtSignal

from ..core.engine import EngineListener, WorkflowEngine
from ..core.workflow import Workflow
from ..services import input_control
from ..services import scheduler as sched


class _Bridge(QObject, EngineListener):
    """Receives engine callbacks on the worker thread; Qt queues them to the GUI."""
    log = pyqtSignal(dict)
    node_state = pyqtSignal(str, str)
    status = pyqtSignal(str)

    def on_log(self, entry):
        self.log.emit(entry)

    def on_node_state(self, node_id, state):
        self.node_state.emit(node_id, state)

    def on_status(self, status):
        self.status.emit(status)


class _Worker(QThread):
    done = pyqtSignal(object)

    def __init__(self, engine: WorkflowEngine, node=None):
        super().__init__()
        self.engine, self.node = engine, node

    def run(self):
        try:
            import pythoncom  # type: ignore  # noqa - optional COM init for some automation libs
            pythoncom.CoInitialize()
        except Exception:
            pass
        s = self.engine.run_single(self.node) if self.node is not None else self.engine.run()
        self.done.emit(s)


class RunManager(QObject):
    started = pyqtSignal(object)           # workflow
    log = pyqtSignal(dict)
    node_state = pyqtSignal(str, str, str) # workflow id, node id, state
    status = pyqtSignal(str)
    finished = pyqtSignal(object)          # RunSummary
    queue_changed = pyqtSignal(int)

    def __init__(self, repo, settings, history):
        super().__init__()
        self.repo, self.settings, self.history = repo, settings, history
        self.engine: Optional[WorkflowEngine] = None
        self.worker: Optional[_Worker] = None
        self.bridge: Optional[_Bridge] = None
        self.workflow: Optional[Workflow] = None
        self.queue: Deque[Tuple[Workflow, str, object]] = deque()

    @property
    def running(self) -> bool:
        return self.worker is not None

    def run(self, wf: Workflow, trigger: str = "manual", node=None) -> bool:
        """Start now, or queue if another run is active. Returns True if started now."""
        if self.running:
            self.queue.append((wf.clone(), trigger, node))
            self.queue_changed.emit(len(self.queue))
            return False
        self._start(wf.clone(), trigger, node)
        return True

    def _start(self, wf: Workflow, trigger: str, node):
        input_control.configure(failsafe=self.settings.get("failsafe", True))
        self.workflow = wf
        self.bridge = _Bridge()
        self.bridge.log.connect(self.log)
        self.bridge.node_state.connect(lambda nid, st, wid=wf.id: self.node_state.emit(wid, nid, st))
        self.bridge.status.connect(self.status)
        self.engine = WorkflowEngine(wf, dict(self.settings), self.bridge, self.repo, trigger)
        target = wf.nodes.get(node) if isinstance(node, str) else None
        self.worker = _Worker(self.engine, target)
        self.worker.done.connect(self._done)
        self.started.emit(wf)
        self.worker.start()

    def _done(self, summary):
        try:
            self.history.append(summary.to_dict())
        except Exception:
            pass
        w, bridge = self.worker, self.bridge
        self.worker = self.engine = self.bridge = None
        if w:
            w.wait(2000)
            w.deleteLater()
        if bridge:
            bridge.deleteLater()     # its queued log signals are already delivered
        self.finished.emit(summary)
        if self.queue:
            wf, trigger, node = self.queue.popleft()
            self.queue_changed.emit(len(self.queue))
            QTimer.singleShot(400, lambda: self._start(wf, trigger, node))

    def stop(self, clear_queue: bool = True):
        if clear_queue and self.queue:
            self.queue.clear()
            self.queue_changed.emit(0)
        if self.engine:
            self.engine.stop()

    def pause(self):
        if self.engine:
            self.engine.pause()

    def resume(self):
        if self.engine:
            self.engine.resume()

    @property
    def paused(self) -> bool:
        return bool(self.engine and self.engine.paused)


class ScheduleDriver(QObject):
    """Fires due schedules. Startup schedules fire only when launched at login."""
    fired = pyqtSignal(str, str)    # schedule name, workflow name
    skipped = pyqtSignal(str)

    def __init__(self, store: sched.ScheduleStore, repo, runner: RunManager):
        super().__init__()
        self.store, self.repo, self.runner = store, repo, runner
        self.timer = QTimer(self)
        self.timer.setInterval(15_000)
        self.timer.timeout.connect(self.tick)

    def start(self, launched_at_startup: bool = False):
        self.timer.start()
        QTimer.singleShot(2000, self.tick)
        if launched_at_startup:
            now = dt.datetime.now()
            for s in self.store.items:
                if sched.startup_allowed(s, now):
                    QTimer.singleShot(max(0, int(s.startup_delay)) * 1000, lambda s=s: self._fire(s))

    def tick(self):
        now = dt.datetime.now()
        for s in list(self.store.items):
            try:
                if sched.is_due(s, now):
                    self._fire(s)
            except Exception:
                continue

    def _fire(self, s: sched.Schedule):
        wf = self.repo.get(s.workflow_id)
        s.last_run = time.time()
        if wf is None:
            s.last_status = "Workflow missing"
            self.store.save()
            self.skipped.emit(f"Schedule '{s.name}': workflow no longer exists")
            return
        if not wf.enabled:
            s.last_status = "Skipped (workflow disabled)"
            self.store.save()
            self.skipped.emit(f"Schedule '{s.name or wf.name}' skipped: workflow is disabled")
            return
        s.last_status = "Started"
        self.store.save()
        self.runner.run(wf, trigger=f"schedule: {s.name or sched.describe(s)}")
        self.fired.emit(s.name or sched.describe(s), wf.name)
