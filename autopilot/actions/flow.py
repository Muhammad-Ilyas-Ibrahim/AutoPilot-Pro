"""Flow-control actions: Start, End, Wait, If Condition, Retry, Run Workflow, Stop."""
from __future__ import annotations

import datetime as dt
import random
import time

from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register, short
from ..core.context import StopRequested
from . import conditions as cond


@register
class StartAction(Action):
    type_id = "start"
    name = "Start"
    category = "Flow"
    icon = "play"
    color = "#22A06B"
    shape = "pill"
    description = "Entry point of the workflow"
    outputs = [("next", "")]
    success_port = failure_port = "next"
    error_handling = False
    testable = False

    def execute(self, ctx, params):
        return ActionResult.success()


@register
class EndAction(Action):
    type_id = "end"
    name = "End"
    category = "Flow"
    icon = "stop"
    color = "#E5484D"
    shape = "pill"
    description = "Finish the workflow"
    outputs = []
    error_handling = False
    testable = False
    fields = [
        Field("message", "Log message", "text", "", placeholder="Optional message to log on finish"),
    ]

    def execute(self, ctx, params):
        if params.get("message"):
            ctx.info(ctx.render(params["message"]))
        return ActionResult.success()


@register
class WaitAction(Action):
    type_id = "wait"
    name = "Wait"
    category = "Flow"
    icon = "clock"
    color = "#22A06B"
    description = "Pause for a while"
    outputs = [("success", "Next")]
    fields = [
        Field("mode", "Wait mode", "choice", "duration",
              options=[("duration", "For a duration"), ("until", "Until a time of day")]),
        Field("seconds", "Duration", "duration", 5.0, visible_if={"mode": ["duration"]}),
        Field("jitter", "Random extra (up to)", "duration", 0.0, TAB_ADVANCED,
              "Adds a random delay between 0 and this value - makes automation look more human.",
              visible_if={"mode": ["duration"]}),
        Field("until", "Time of day (HH:MM)", "text", "09:00", visible_if={"mode": ["until"]},
              placeholder="HH:MM"),
    ]

    @classmethod
    def summary(cls, p):
        if p.get("mode") == "until":
            return f"Until {p.get('until')}"
        s = float(p.get("seconds") or 0)
        return f"{s:g} seconds" if s < 120 else f"{s / 60:g} minutes"

    def execute(self, ctx, params):
        if params.get("mode") == "until":
            from ..services.scheduler import _hm
            now = dt.datetime.now()
            target = dt.datetime.combine(now.date(), _hm(params.get("until", "00:00")))
            if target < now:
                target += dt.timedelta(days=1)
            secs = (target - now).total_seconds()
            ctx.info(f"Waiting until {target:%H:%M} ({secs / 60:.0f} min)")
            ctx.sleep(secs)
            return ActionResult.success()
        secs = float(params.get("seconds") or 0) + random.uniform(0, float(params.get("jitter") or 0))
        ctx.info(f"Waiting {secs:.1f}s")
        ctx.sleep(secs)
        return ActionResult.success()


@register
class IfConditionAction(Action):
    type_id = "if"
    name = "If Condition"
    category = "Flow"
    icon = "branch"
    color = "#E8A317"
    description = "Branch on one or more conditions"
    outputs = [("true", "Yes"), ("false", "No")]
    success_port, failure_port = "true", "false"
    error_handling = False
    branching = True
    fields = [
        Field("question", "Label", "text", "", placeholder="e.g. Meeting joined?",
              help="Shown on the canvas node."),
        Field("combine", "Combine conditions", "choice", "all",
              options=[("all", "ALL must be true (AND)"), ("any", "ANY can be true (OR)")]),
        Field("conditions", "Conditions", "conditions", None),
        Field("wait_timeout", "Keep checking for up to", "duration", 0.0, TAB_ADVANCED,
              "Re-evaluate until the conditions become true or this time passes. 0 = check once.",
              section="Polling"),
        Field("check_interval", "Check every", "duration", 1.0, TAB_ADVANCED, section="Polling"),
        Field("negate", "Invert the result (NOT)", "bool", False, TAB_ADVANCED, section="Logic"),
    ]

    @classmethod
    def defaults(cls):
        d = super().defaults()
        d["conditions"] = [cond.default_condition()]
        return d

    @classmethod
    def summary(cls, p):
        if p.get("question"):
            return p["question"]
        cs = p.get("conditions") or []
        if not cs:
            return "No conditions"
        join = " AND " if p.get("combine", "all") == "all" else " OR "
        return short(join.join(cond.describe(c) for c in cs), 40)

    def execute(self, ctx, params):
        conds = params.get("conditions") or []
        timeout = float(params.get("wait_timeout") or 0)
        interval = max(0.1, float(params.get("check_interval") or 1))
        deadline = time.time() + timeout
        while True:
            result = cond.evaluate_all(ctx, conds, params.get("combine", "all"))
            if params.get("negate"):
                result = not result
            if result or time.time() >= deadline:
                break
            ctx.sleep(interval)
        ctx.info(f"Condition {'met' if result else 'not met'} → {'Yes' if result else 'No'}")
        return ActionResult(True, "true" if result else "false")


@register
class RetryAction(Action):
    type_id = "retry"
    name = "Retry"
    category = "Flow"
    icon = "refresh"
    color = "#6E56CF"
    description = "Loop back a limited number of times"
    outputs = [("again", "Retry"), ("exhausted", "Give up")]
    success_port, failure_port = "again", "exhausted"
    error_handling = False
    branching = True
    fields = [
        Field("max_attempts", "Maximum retries", "int", 3, maximum=100000,
              help="Connect 'Retry' back to the step to repeat. After this many loops 'Give up' is followed."),
        Field("delay", "Wait before retrying", "duration", 30.0),
        Field("info", "", "info", "Tip: drag the Retry output back to an earlier step to form a loop."),
    ]

    @classmethod
    def summary(cls, p):
        return f"After {float(p.get('delay') or 0):g} seconds · max {p.get('max_attempts')}"

    def execute(self, ctx, params):
        key = ctx.current_node.id
        count = ctx.retry_counters.get(key, 0) + 1
        limit = int(params.get("max_attempts") or 0)
        if count > limit:
            ctx.retry_counters[key] = 0
            ctx.warn(f"Retry limit reached ({limit})")
            return ActionResult(True, "exhausted")
        ctx.retry_counters[key] = count
        ctx.stats["retries"] += 1
        delay = float(params.get("delay") or 0)
        ctx.log("retry", f"Retry {count}/{limit} in {delay:g}s")
        ctx.sleep(delay)
        return ActionResult(True, "again")


@register
class RunWorkflowAction(Action):
    type_id = "run_workflow"
    name = "Run Workflow"
    category = "Flow"
    icon = "workflow"
    color = "#3B82F6"
    description = "Execute another saved workflow"
    outputs = [("success", "Done"), ("failure", "Failed")]
    fields = [
        Field("workflow", "Workflow", "workflow", ""),
    ]

    @classmethod
    def summary(cls, p):
        return "Run another workflow" if not p.get("workflow") else "Sub-workflow"

    def execute(self, ctx, params):
        ref = params.get("workflow")
        if not ref or not ctx.repo:
            raise ValueError("No workflow selected")
        wf = ctx.repo.get(ref)
        if not wf:
            raise ValueError(f"Workflow not found: {ref}")
        engine = ctx.engine
        status = engine.run_subworkflow(wf)
        if status == "Completed":
            return ActionResult.success(f"Workflow '{wf.name}' completed")
        return ActionResult.failure(f"Workflow '{wf.name}' ended: {status}")


@register
class StopAction(Action):
    type_id = "stop"
    name = "Stop Workflow"
    category = "Flow"
    icon = "octagon"
    color = "#E5484D"
    description = "End the run with a status"
    outputs = []
    error_handling = False
    testable = False
    fields = [
        Field("status", "Finish as", "choice", "Failed",
              options=[("Completed", "Completed (success)"), ("Failed", "Failed"), ("Stopped", "Stopped")]),
        Field("message", "Message", "text", "", placeholder="Reason shown in the log"),
    ]

    @classmethod
    def summary(cls, p):
        return f"Finish as {p.get('status', 'Failed').lower()}"

    def execute(self, ctx, params):
        msg = ctx.render(params.get("message") or "")
        if msg:
            ctx.info(msg)
        status = params.get("status", "Failed")
        raise StopRequested("stopped" if status == "Stopped" else status, msg)
