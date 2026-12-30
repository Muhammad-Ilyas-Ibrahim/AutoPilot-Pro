"""Sample workflows installed on first launch.

"Zoom Meeting Joiner" is a node-for-node recreation of the original
JoinMeeting.py + zoom-startup-check.bat, built entirely from flow steps.
"""
from __future__ import annotations

import shutil

from . import paths
from .core.action import get_action
from .core.workflow import Node, Workflow, new_id
from .services import scheduler as sched

ZOOM_URL_PLACEHOLDER = "https://zoom.us/j/YOUR_MEETING_ID"


def zoom_url() -> str:
    """The meeting link is private (it embeds the password), so it lives in a git-ignored file."""
    f = paths.SAMPLES_DIR / "zoom_url.txt"
    try:
        url = f.read_text(encoding="utf-8").strip()
        return url or ZOOM_URL_PLACEHOLDER
    except OSError:
        return ZOOM_URL_PLACEHOLDER


def _asset(name: str) -> str:
    src = paths.SAMPLES_DIR / "images" / name
    if not src.exists():
        return ""
    paths.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    dest = f"sample_{name}"
    if not (paths.ASSETS_DIR / dest).exists():
        shutil.copy2(src, paths.ASSETS_DIR / dest)
    return dest


def _node(wf: Workflow, type_id: str, title: str, x: float, y: float, **params) -> str:
    cls = get_action(type_id)
    p = cls.defaults()
    p.update(params)
    n = Node(id=new_id("n_"), type=type_id, title=title, params=p, x=x, y=y)
    wf.add_node(n)
    return n.id


def zoom_joiner() -> Workflow:
    wf = Workflow(name="Zoom Meeting Joiner", group="Meetings",
                  description="Opens the Zoom link, clicks through the browser prompt and the Join button, "
                              "then confirms the meeting state and reports to Discord. Recreated from "
                              "JoinMeeting.py.")
    fail_alert = dict(notify_on_failure=True, notify_screenshot=True, on_failure="stop_fail",
                      notify_message="Automation stopped because **{node}** was not found.")
    s = _node(wf, "start", "Start", 0, 0)
    o = _node(wf, "open_url", "Open URL", 0, 110, url=zoom_url(), browser="default", wait_after=5.0)
    b1 = _node(wf, "find_widget", "Find Widget", 0, 220, mode="click", label="Join from Zoom Workplace app",
               image=_asset("button1.png"), confidence=80, timeout=30.0, interval=0.5, **fail_alert)
    w = _node(wf, "wait", "Wait", 0, 330, seconds=10.0)
    b2 = _node(wf, "find_widget", "Find Widget", 0, 440, mode="click", label="Join",
               image=_asset("button2.png"), confidence=80, timeout=30.0, interval=0.5, **fail_alert)
    cond = _node(wf, "if", "If Condition", 0, 550, question="Meeting joined?", combine="any", wait_timeout=30.0,
                 check_interval=1.0, conditions=[
                     {"type": "image_visible", "image": _asset("waiting_for_host.png"), "confidence": 80},
                     {"type": "image_visible", "image": _asset("MeetingJoined_Sign_1.png"), "confidence": 80},
                     {"type": "image_visible", "image": _asset("MeetingJoined_Sign_2.png"), "confidence": 80},
                 ])
    ok = _node(wf, "discord", "Send Discord Message", -140, 670, send="text",
               message="Meeting joined successfully.\nWaiting for the host to start the meeting.")
    bad = _node(wf, "discord", "Send Discord Message", 140, 670, send="both", source="screen",
                message="Meeting status not found - screenshot of the current screen attached.")
    stop = _node(wf, "stop", "Stop Workflow", 140, 780, status="Failed", message="Meeting status not found")
    end = _node(wf, "end", "End", -140, 790)
    for a, port, b in [(s, "next", o), (o, "success", b1), (b1, "success", w), (w, "success", b2),
                       (b2, "success", cond), (cond, "true", ok), (cond, "false", bad), (ok, "success", end),
                       (bad, "success", stop)]:
        wf.connect(a, port, b)
    return wf


def widget_monitor() -> Workflow:
    wf = Workflow(name="Widget Change Monitor", group="Monitoring",
                  description="Checks a screen area every 10 seconds. When it changes, posts a screenshot to "
                              "Discord and keeps watching. Select the area in the Monitor step first.")
    s = _node(wf, "start", "Start", 0, 0)
    m = _node(wf, "monitor", "Monitor Screen", 0, 110, mode="region_change", interval=10.0, sensitivity=1.0,
              compare_to="initial", max_duration=0.0)
    d = _node(wf, "discord", "Send Discord Message", -140, 230, send="both", source="screen",
              message="Change detected at {time} ({change_percent}% of the area changed)")
    end = _node(wf, "end", "End", 140, 230)
    wf.connect(s, "next", m)
    wf.connect(m, "changed", d)
    wf.connect(m, "timeout", end)
    wf.connect(d, "success", m)
    return wf


def install(repo, store, settings) -> None:
    if settings.get("first_run_done"):
        return
    try:
        z = zoom_joiner()
        repo.save(z)
        repo.save(widget_monitor())
        # Mirrors zoom-startup-check.bat: weekdays, 10:45-12:15, at login. Disabled so it does not
        # double-run alongside the existing batch file until the user switches it on.
        store.upsert(sched.Schedule(workflow_id=z.id, name="Join class on weekdays", enabled=False,
                                    kind="startup", days=[0, 1, 2, 3, 4], window_enabled=True,
                                    window_start="10:45", window_end="12:15", startup_delay=30))
        settings["groups"] = sorted(set(settings.get("groups", []) + ["Meetings", "Monitoring"]))
    finally:
        settings["first_run_done"] = True
        settings.save()
