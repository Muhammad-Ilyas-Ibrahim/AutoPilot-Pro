"""Per-run execution context shared by every action in a run."""
from __future__ import annotations

import datetime as _dt
import re
import threading
import time
from typing import Any, Callable, Dict, Optional


class StopRequested(Exception):
    """Raised inside actions when the user (or a Stop node) ends the run."""

    def __init__(self, status: str = "stopped", message: str = ""):
        super().__init__(message or status)
        self.status = status
        self.message = message


_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_\.]*)\}")


class RunContext:
    def __init__(self, workflow, settings: Dict, log_fn: Callable, repo=None,
                 trigger: str = "manual"):
        self.workflow = workflow
        self.settings = settings or {}
        self._log_fn = log_fn
        self.repo = repo
        self.trigger = trigger
        self.vars: Dict[str, Any] = {}
        self.stop_event = threading.Event()
        self.resume_event = threading.Event()
        self.resume_event.set()
        self.current_node = None
        self.last_result: Optional[bool] = None
        self.last_error: str = ""
        self.last_screenshot: Optional[str] = None
        self.depth = 0
        self.stats = {"actions": 0, "errors": 0, "retries": 0, "succeeded": 0, "failed": 0}
        self.retry_counters: Dict[str, int] = {}
        self.started = time.time()

    # ---------------------------------------------------------- logging
    def log(self, level: str, message: str, node_id: Optional[str] = None) -> None:
        nid = node_id if node_id is not None else (self.current_node.id if self.current_node else None)
        self._log_fn(level, message, nid)

    def info(self, msg): self.log("info", msg)
    def warn(self, msg): self.log("warning", msg)
    def debug(self, msg): self.log("debug", msg)

    # ---------------------------------------------------------- control
    @property
    def stopped(self) -> bool:
        return self.stop_event.is_set()

    def check(self) -> None:
        """Honour pause/stop requests. Call frequently from long actions."""
        if self.stop_event.is_set():
            raise StopRequested("stopped", "Stopped by user")
        while not self.resume_event.is_set():
            if self.stop_event.wait(0.1):
                raise StopRequested("stopped", "Stopped by user")
        if self.stop_event.is_set():
            raise StopRequested("stopped", "Stopped by user")

    def sleep(self, seconds: float) -> None:
        """Interruptible sleep - pausing freezes the remaining time."""
        remaining = max(0.0, float(seconds or 0))
        while remaining > 0:
            self.check()
            chunk = min(0.05, remaining)
            time.sleep(chunk)
            remaining -= chunk
        self.check()

    def elapsed(self) -> float:
        return time.time() - self.started

    # ------------------------------------------------------- templating
    def builtins(self) -> Dict[str, Any]:
        now = _dt.datetime.now()
        node = self.current_node
        return {
            "workflow": self.workflow.name if self.workflow else "",
            "node": (node.title if node else ""),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "datetime": now.strftime("%Y-%m-%d %H:%M:%S"),
            "weekday": now.strftime("%A"),
            "last_error": self.last_error or "none",
            "last_result": self.last_result,
            "trigger": self.trigger,
            "elapsed": f"{self.elapsed():.1f}s",
        }

    def render(self, text: Any) -> Any:
        """Replace {placeholders} with variables / built-ins. Unknown ones stay as-is."""
        if not isinstance(text, str) or "{" not in text:
            return text
        values = self.builtins()
        values.update(self.vars)

        def repl(m):
            key = m.group(1)
            return str(values[key]) if key in values else m.group(0)
        return _PLACEHOLDER.sub(repl, text)

    def webhook(self, override: str = "") -> str:
        url = (override or "").strip() or (self.settings.get("discord_webhook") or "").strip()
        return url
