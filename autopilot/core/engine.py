"""Workflow execution engine (pure Python - no Qt).

The engine walks the graph from the Start node. For each node it applies the
delay/retry/error-handling settings, executes the action and chooses the output
port to follow. UI layers observe progress through an :class:`EngineListener`.
"""
from __future__ import annotations

import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .action import ActionResult, get_action
from .context import RunContext, StopRequested
from .workflow import Node, Workflow

# Run statuses
RUNNING, PAUSED, COMPLETED, FAILED, STOPPED = "Running", "Paused", "Completed", "Failed", "Stopped"
# Node states
N_RUNNING, N_SUCCESS, N_FAILURE, N_SKIPPED = "running", "success", "failure", "skipped"

MAX_DEPTH = 8


class EngineListener:
    def on_log(self, entry: Dict) -> None: ...
    def on_node_state(self, node_id: str, state: str) -> None: ...
    def on_status(self, status: str) -> None: ...


@dataclass
class RunSummary:
    run_id: str
    workflow_id: str
    workflow_name: str
    trigger: str
    started: float
    ended: float = 0.0
    status: str = RUNNING
    message: str = ""
    actions: int = 0
    errors: int = 0
    retries: int = 0
    logs: List[Dict] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return max(0.0, (self.ended or time.time()) - self.started)

    def to_dict(self) -> Dict:
        return {
            "run_id": self.run_id, "workflow_id": self.workflow_id,
            "workflow_name": self.workflow_name, "trigger": self.trigger,
            "started": self.started, "ended": self.ended, "status": self.status,
            "message": self.message, "actions": self.actions, "errors": self.errors,
            "retries": self.retries, "duration": round(self.duration, 2), "logs": self.logs,
        }


class _Finish(Exception):
    def __init__(self, status: str, message: str = ""):
        super().__init__(message)
        self.status, self.message = status, message


class WorkflowEngine:
    def __init__(self, workflow: Workflow, settings: Dict, listener: Optional[EngineListener] = None,
                 repo=None, trigger: str = "manual"):
        self.workflow = workflow
        self.listener = listener or EngineListener()
        self.settings = settings or {}
        self.summary = RunSummary(uuid.uuid4().hex[:12], workflow.id, workflow.name, trigger, time.time())
        self.ctx = RunContext(workflow, self.settings, self._log, repo=repo, trigger=trigger)
        self.ctx.engine = self

    # ------------------------------------------------------------ control
    def stop(self) -> None:
        self.ctx.stop_event.set()
        self.ctx.resume_event.set()

    def pause(self) -> None:
        if self.summary.status == RUNNING:
            self.ctx.resume_event.clear()
            self._set_status(PAUSED)
            self._log("warning", "Paused")

    def resume(self) -> None:
        if self.summary.status == PAUSED:
            self.ctx.resume_event.set()
            self._set_status(RUNNING)
            self._log("info", "Resumed")

    @property
    def paused(self) -> bool:
        return not self.ctx.resume_event.is_set()

    # ------------------------------------------------------------ logging
    def _log(self, level: str, message: str, node_id: Optional[str] = None) -> None:
        entry = {"t": time.time(), "level": level, "msg": str(message), "node": node_id}
        self.summary.logs.append(entry)
        if len(self.summary.logs) > 5000:
            del self.summary.logs[:1000]
        try:
            self.listener.on_log(entry)
        except Exception:
            pass

    def _set_status(self, status: str) -> None:
        self.summary.status = status
        try:
            self.listener.on_status(status)
        except Exception:
            pass

    def _node_state(self, node_id: str, state: str) -> None:
        try:
            self.listener.on_node_state(node_id, state)
        except Exception:
            pass

    # ---------------------------------------------------------------- run
    def run(self) -> RunSummary:
        wf = self.workflow
        self._set_status(RUNNING)
        self._log("start", f"Starting workflow: {wf.name}")
        try:
            status, message = self._run_graph(wf, depth=0)
        except StopRequested as e:
            status, message = (STOPPED if e.status == "stopped" else e.status), e.message
        except Exception as e:  # engine bug safety-net
            status, message = FAILED, f"Internal error: {e}"
            self._log("error", traceback.format_exc())
        return self._finish(status, message)

    def run_single(self, node: Node) -> RunSummary:
        """Execute one node in isolation (the inspector's *Test action*)."""
        self._set_status(RUNNING)
        self._log("start", f"Testing action: {node.title or node.type}")
        try:
            port, ok = self._execute_node(node, self.workflow)
            status = COMPLETED if ok else FAILED
            message = f"Result: {self._port_label(node, port)}"
        except StopRequested as e:
            status, message = STOPPED, e.message
        except _Finish as f:
            status, message = f.status, f.message
        return self._finish(status, message)

    def _finish(self, status: str, message: str) -> RunSummary:
        s = self.summary
        s.ended = time.time()
        s.actions, s.errors, s.retries = (self.ctx.stats["actions"], self.ctx.stats["errors"],
                                          self.ctx.stats["retries"])
        s.message = message
        if status == COMPLETED:
            self._log("success", f"Automation completed successfully in {s.duration:.1f}s")
        elif status == STOPPED:
            self._log("warning", f"Automation stopped after {s.duration:.1f}s")
        else:
            self._log("error", f"Automation failed after {s.duration:.1f}s" + (f": {message}" if message else ""))
        self._set_status(status)
        return s

    # ------------------------------------------------------------ graph walk
    def run_subworkflow(self, workflow: Workflow) -> str:
        """Run another workflow inside the current run. Returns its final status."""
        depth = self.ctx.depth + 1
        if depth > MAX_DEPTH:
            raise RuntimeError("Too many nested workflows (possible recursion)")
        prev_wf, prev_node, prev_depth = self.ctx.workflow, self.ctx.current_node, self.ctx.depth
        self._log("info", f"▶ Entering workflow: {workflow.name}")
        try:
            self.ctx.depth = depth
            status, msg = self._run_graph(workflow, depth)
        finally:
            self.ctx.workflow, self.ctx.current_node, self.ctx.depth = prev_wf, prev_node, prev_depth
        self._log("info", f"◀ Returned from {workflow.name}: {status}")
        return status

    def _run_graph(self, wf: Workflow, depth: int):
        self.ctx.workflow = wf
        node = wf.start_node()
        if node is None:
            return FAILED, "Workflow has no Start node"
        step_pause = float(self.settings.get("step_delay", 0.02))
        try:
            while node is not None:
                self.ctx.check()
                port, ok = self._execute_node(node, wf)
                if node.type == "end":
                    return COMPLETED, ""
                nxt = wf.next_node(node.id, port) if port else None
                if nxt is None:
                    if not ok:
                        return FAILED, self.ctx.last_error or f"'{node.title}' failed"
                    return COMPLETED, ""
                node = nxt
                if step_pause:
                    time.sleep(step_pause)
        except _Finish as f:
            return f.status, f.message
        return COMPLETED, ""

    def _port_label(self, node: Node, port: Optional[str]) -> str:
        cls = get_action(node.type)
        return cls.port_label(port) if (cls and port) else str(port)

    # ------------------------------------------------------------ one node
    def _execute_node(self, node: Node, wf: Workflow):
        """Run a node with its timing / retry / error policy.

        Returns (port_to_follow, ok). Raises _Finish to end the run.
        """
        ctx = self.ctx
        cls = get_action(node.type)
        if cls is None:
            ctx.last_error = f"Unknown action type '{node.type}'"
            self._log("error", ctx.last_error, node.id)
            raise _Finish(FAILED, ctx.last_error)

        ctx.current_node = node
        title = node.title or cls.name
        if not node.enabled:
            self._node_state(node.id, N_SKIPPED)
            self._log("debug", f"Skipped (disabled): {title}", node.id)
            return cls.success_port, True

        params = cls.with_defaults(node.params)
        self._node_state(node.id, N_RUNNING)
        if cls.error_handling:
            ctx.stats["actions"] += 1
        if params.get("delay_before"):
            ctx.sleep(float(params["delay_before"]))

        attempts = 1 + max(0, int(params.get("retries") or 0))
        result: Optional[ActionResult] = None
        exception = False
        for attempt in range(1, attempts + 1):
            ctx.check()
            exception = False
            try:
                result = cls().execute(ctx, params)
                if result is None:
                    result = ActionResult.success()
            except StopRequested as e:
                self._node_state(node.id, N_SUCCESS if e.status == COMPLETED else N_FAILURE)
                raise
            except _Finish:
                self._node_state(node.id, N_FAILURE)
                raise
            except Exception as e:
                exception = True
                ctx.stats["errors"] += 1
                result = ActionResult.failure(f"{type(e).__name__}: {e}")
                self._log("error", f"{title}: {result.message}", node.id)
                if self.settings.get("verbose_errors"):
                    self._log("debug", traceback.format_exc(), node.id)
            if result.ok:
                break
            if attempt < attempts:
                ctx.stats["retries"] += 1
                delay = float(params.get("retry_delay") or 0)
                self._log("retry", f"{title}: attempt {attempt} failed"
                          f"{' - ' + result.message if result.message and not exception else ''}. "
                          f"Retrying in {delay:g}s ({attempt + 1}/{attempts})", node.id)
                ctx.sleep(delay)

        port = result.port or (cls.success_port if result.ok else cls.failure_port)
        ctx.last_result = result.ok
        ctx.vars["last_result"] = result.ok
        for k, v in (result.data or {}).items():
            ctx.vars[k] = v

        if result.ok:
            ctx.stats["succeeded"] += 1 if cls.error_handling else 0
            self._node_state(node.id, N_SUCCESS)
            if result.message:
                self._log("success", result.message, node.id)
            if params.get("delay_after"):
                ctx.sleep(float(params["delay_after"]))
            return port, True

        # ---------------------------------------------------------- failure
        ctx.stats["failed"] += 1
        ctx.last_error = result.message or "Action failed"
        self._node_state(node.id, N_FAILURE)
        if not exception:
            self._log("warning", f"{title}: {ctx.last_error}", node.id)

        if not cls.error_handling:
            if exception:          # e.g. an If whose image is missing must not silently go "No"
                raise _Finish(FAILED, ctx.last_error)
            return port, False

        if params.get("notify_on_failure"):
            self._send_failure_alert(params)

        policy = params.get("on_failure", "branch")
        if exception and params.get("on_exception", "same") != "same":
            policy = params["on_exception"]

        if policy == "continue":
            self._log("info", f"Continuing despite failure ({title})", node.id)
            return cls.success_port, True
        if policy == "stop_fail":
            raise _Finish(FAILED, ctx.last_error)
        if policy == "stop_ok":
            self._log("info", "Stopping (configured to finish on failure)", node.id)
            raise _Finish(COMPLETED, "")
        if policy == "run_workflow":
            target = params.get("fallback_workflow")
            if target and ctx.repo:
                sub = ctx.repo.get(target)
                if sub:
                    self.run_subworkflow(sub)
                else:
                    self._log("error", f"Fallback workflow not found: {target}", node.id)
            raise _Finish(FAILED, ctx.last_error)
        # "branch": follow the failure port if connected
        if wf.edge_from(node.id, port) is None:
            raise _Finish(FAILED, ctx.last_error)
        self._log("info", f"Following '{self._port_label(node, port)}' branch", node.id)
        return port, True

    def _send_failure_alert(self, params: Dict) -> None:
        from ..services import discord
        ctx = self.ctx
        url = ctx.webhook(params.get("notify_webhook", ""))
        if not url:
            self._log("warning", "Discord alert skipped: no webhook configured")
            return
        try:
            shot = None
            if params.get("notify_screenshot"):
                from ..services import vision
                shot = vision.save_screenshot(prefix="failure")
            discord.send(url, ctx.render(params.get("notify_message", "")), image_path=shot,
                         username=ctx.settings.get("discord_username") or None)
            self._log("info", "Failure alert sent to Discord")
        except Exception as e:
            self._log("error", f"Could not send Discord alert: {e}")
