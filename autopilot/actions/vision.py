"""Image-based actions: Find Widget (detect / move / click / notify) and Monitor."""
from __future__ import annotations

import time

from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register
from ..services import input_control as ic
from ..services import storage

FIND_MODES = [
    ("detect", "Detect only (True / False)"),
    ("move", "Detect and Move"),
    ("click", "Detect and Click"),
    ("notify", "Detect and Notify (Discord)"),
    ("wait_gone", "Wait until it disappears"),
]
MODE_SHORT = {"detect": "Detect", "move": "Detect and Move", "click": "Detect and Click",
              "notify": "Detect and Notify", "wait_gone": "Wait until gone"}

CLICK_BUTTONS = [("left", "Left click"), ("right", "Right click"), ("middle", "Middle click")]
CLICK_COUNTS = [(1, "Single"), (2, "Double"), (3, "Triple")]


def _image_path(ref: str) -> str:
    p = storage.asset_path(ref)
    if not p:
        raise ValueError("No reference image selected")
    if not p.exists():
        raise FileNotFoundError(f"Reference image missing: {p.name}")
    return str(p)


def _region(v):
    if v and len(v) == 4 and v[2] > 0 and v[3] > 0:
        return tuple(int(x) for x in v)
    return None


def _send_discord(ctx, params, message: str, screenshot: bool, region=None) -> None:
    from ..services import discord, vision
    url = ctx.webhook(params.get("webhook", ""))
    if not url:
        raise ValueError("No Discord webhook configured (set one in the action or in Settings)")
    shot = vision.save_screenshot("notify", region) if screenshot else None
    if shot:
        ctx.last_screenshot = shot
    discord.send(url, ctx.render(message), shot, ctx.settings.get("discord_username") or None)
    ctx.info("Discord notification sent" + (" with screenshot" if shot else ""))


@register
class FindWidgetAction(Action):
    type_id = "find_widget"
    name = "Find Widget"
    category = "Vision"
    icon = "image"
    color = "#6D5BF5"
    description = "Locate a button or image on screen"
    outputs = [("success", "Found"), ("failure", "Not found")]
    fields = [
        Field("mode", "Action type", "choice", "click", options=FIND_MODES),
        Field("label", "Widget name", "text", "", placeholder="e.g. Join",
              help="Shown on the canvas node and in logs."),
        Field("image", "Reference image", "image", ""),
        Field("confidence", "Match confidence", "slider", 90, minimum=50, maximum=100, suffix="%",
              help="How closely the screen must match the reference image."),
        Field("timeout", "Timeout", "duration", 15.0,
              help="Keep searching for this long before giving up."),
        Field("interval", "Search interval", "duration", 0.5),
        Field("button", "Mouse button", "choice", "left", options=CLICK_BUTTONS,
              visible_if={"mode": ["click"]}, section="Click"),
        Field("clicks", "Click type", "choice", 1, options=CLICK_COUNTS,
              visible_if={"mode": ["click"]}, section="Click"),
        Field("webhook", "Discord webhook (blank = default)", "webhook", "",
              visible_if={"mode": ["notify"]}, section="Notification"),
        Field("message", "Message", "multiline", "Widget detected in **{workflow}** at {time}",
              visible_if={"mode": ["notify"]}, section="Notification"),
        Field("screenshot", "Include screenshot", "bool", True,
              visible_if={"mode": ["notify"]}, section="Notification"),
        Field("offset_x", "Click offset X", "int", 0, TAB_ADVANCED, minimum=-5000, maximum=5000,
              suffix=" px", section="Pointer"),
        Field("offset_y", "Click offset Y", "int", 0, TAB_ADVANCED, minimum=-5000, maximum=5000,
              suffix=" px", section="Pointer"),
        Field("move_duration", "Mouse travel time", "duration", 0.3, TAB_ADVANCED, section="Pointer"),
        Field("engine", "Mouse engine", "choice", "pyautogui", TAB_ADVANCED, options=ic.ENGINES,
              section="Pointer", disabled_options=ic.UNAVAILABLE),
        Field("grayscale", "Grayscale matching (faster)", "bool", True, TAB_ADVANCED, section="Matching"),
        Field("multiscale", "Tolerate size differences (multi-scale)", "bool", False, TAB_ADVANCED,
              "Also searches at 67–150% scale. Slower, but survives DPI / zoom changes.",
              section="Matching"),
        Field("region", "Search area (blank = all screens)", "region", None, TAB_ADVANCED,
              section="Matching"),
    ]

    @classmethod
    def summary(cls, p):
        mode = MODE_SHORT.get(p.get("mode"), "Detect")
        label = p.get("label") or ""
        return f"{mode}" + (f": {label}" if label else "")

    def execute(self, ctx, params):
        from ..services import vision
        path = _image_path(params.get("image", ""))
        mode = params.get("mode", "click")
        conf = float(params.get("confidence") or 90) / 100.0
        timeout = float(params.get("timeout") or 0)
        interval = max(0.05, float(params.get("interval") or 0.5))
        region = _region(params.get("region"))
        gray, multi = bool(params.get("grayscale", True)), bool(params.get("multiscale"))
        deadline = time.time() + timeout

        if mode == "wait_gone":
            while True:
                ctx.check()
                if vision.locate(path, conf, region, gray, multi) is None:
                    return ActionResult.success("Widget disappeared")
                if time.time() >= deadline:
                    return ActionResult.failure(f"Widget still visible after {timeout:g}s")
                ctx.sleep(interval)

        match, best = None, 0.0
        while True:
            ctx.check()
            m = vision.best_match(path, region, gray, multi)
            if m:
                best = max(best, m.score)
                if m.score >= conf:
                    match = m
                    break
            if time.time() >= deadline:
                break
            ctx.sleep(interval)

        if not match:
            return ActionResult.failure(f"Widget not found within {timeout:g}s (best match {best:.0%})",
                                        found=False)

        cx, cy = match.center
        cx += int(params.get("offset_x") or 0)
        cy += int(params.get("offset_y") or 0)
        data = {"found": True, "found_x": cx, "found_y": cy, "found_score": round(match.score, 3)}
        ctx.debug(f"Match {match.score:.0%} at ({cx}, {cy})")
        engine = params.get("engine", "pyautogui")
        if mode == "move":
            ic.move(cx, cy, float(params.get("move_duration") or 0.3), engine)
            return ActionResult.success(f"Found widget and moved to ({cx}, {cy})", **data)
        if mode == "click":
            ic.click(cx, cy, params.get("button", "left"), int(params.get("clicks") or 1), engine,
                     float(params.get("move_duration") or 0.3))
            return ActionResult.success(f"Found and clicked the widget at ({cx}, {cy})", **data)
        if mode == "notify":
            _send_discord(ctx, params, params.get("message", ""), bool(params.get("screenshot", True)))
            return ActionResult.success("Widget detected - notification sent", **data)
        return ActionResult.success(f"Widget detected ({match.score:.0%} match)", **data)


MONITOR_MODES = [
    ("region_change", "Screen area changes"),
    ("image_appears", "Image appears"),
    ("image_disappears", "Image disappears"),
    ("differs_from_image", "Screen area differs from reference image"),
]


@register
class MonitorAction(Action):
    type_id = "monitor"
    name = "Monitor Screen"
    category = "Vision"
    icon = "eye"
    color = "#D6409F"
    description = "Watch a widget or area until it changes"
    outputs = [("changed", "Changed"), ("timeout", "No change")]
    success_port, failure_port = "changed", "timeout"
    branching = True
    fields = [
        Field("mode", "Watch for", "choice", "region_change", options=MONITOR_MODES),
        Field("region", "Screen area", "region", None,
              visible_if={"mode": ["region_change", "differs_from_image"]},
              help="Select the widget area to watch. Blank = entire screen."),
        Field("image", "Reference image", "image", "",
              visible_if={"mode": ["image_appears", "image_disappears", "differs_from_image"]}),
        Field("compare_to", "Compare against", "choice", "initial",
              options=[("initial", "State when monitoring started"), ("previous", "Previous check")],
              visible_if={"mode": ["region_change"]}),
        Field("sensitivity", "Change threshold", "float", 1.0, minimum=0.01, maximum=100, step=0.5,
              decimals=2, suffix=" %", visible_if={"mode": ["region_change", "differs_from_image"]},
              help="Percentage of pixels that must change. Lower = more sensitive."),
        Field("confidence", "Match confidence", "slider", 85, minimum=50, maximum=100, suffix="%",
              visible_if={"mode": ["image_appears", "image_disappears"]}),
        Field("interval", "Check every", "duration", 10.0),
        Field("max_duration", "Maximum monitoring time (0 = forever)", "duration", 0.0),
        Field("notify", "Send Discord message on change", "bool", False, section="Notification"),
        Field("webhook", "Discord webhook (blank = default)", "webhook", "",
              visible_if={"notify": [True]}, section="Notification"),
        Field("message", "Message", "multiline",
              "Change detected by **{workflow}** at {time} ({change_percent}% changed)",
              visible_if={"notify": [True]}, section="Notification"),
        Field("screenshot", "Attach screenshot of the changed state", "bool", True,
              visible_if={"notify": [True]}, section="Notification"),
        Field("full_screenshot", "Screenshot the entire screen (not just the area)", "bool", False,
              TAB_ADVANCED, visible_if={"notify": [True]}, section="Notification"),
        Field("info", "", "info",
              "Loop tip: connect 'Changed' → Discord/other steps → back into this Monitor "
              "to keep watching continuously.", TAB_ADVANCED),
    ]

    @classmethod
    def summary(cls, p):
        mode = dict(MONITOR_MODES).get(p.get("mode"), "")
        return f"{mode} · every {float(p.get('interval') or 0):g}s"

    def execute(self, ctx, params):
        from ..services import vision
        mode = params.get("mode", "region_change")
        interval = max(0.2, float(params.get("interval") or 10))
        max_dur = float(params.get("max_duration") or 0)
        started = time.time()
        region = _region(params.get("region"))
        threshold = float(params.get("sensitivity") or 1.0)
        conf = float(params.get("confidence") or 85) / 100
        checks = 0

        def timed_out():
            return max_dur > 0 and time.time() - started >= max_dur

        baseline = None
        if mode == "region_change":
            baseline, _ = vision.grab(region)
            ctx.info("Monitoring started - baseline captured")
        elif mode == "differs_from_image":
            baseline = vision.load_image(_image_path(params.get("image", "")))
        else:
            _image_path(params.get("image", ""))

        change_pct = 0.0
        while True:
            ctx.check()
            checks += 1
            changed = False
            if mode in ("region_change", "differs_from_image"):
                current, _ = vision.grab(region)
                change_pct = vision.difference_percent(baseline, current)
                changed = change_pct >= threshold
                if not changed and mode == "region_change" and params.get("compare_to") == "previous":
                    baseline = current
            else:
                visible = vision.locate(_image_path(params["image"]), conf) is not None
                changed = visible if mode == "image_appears" else not visible
                change_pct = 100.0 if changed else 0.0
            if changed:
                break
            if checks % 6 == 1:
                ctx.debug(f"No change ({change_pct:.2f}%) - next check in {interval:g}s")
            if timed_out():
                ctx.vars["change_percent"] = round(change_pct, 2)
                return ActionResult(True, "timeout", f"No change detected in {max_dur:g}s")
            ctx.sleep(interval)

        ctx.vars["change_percent"] = round(change_pct, 2)
        ctx.log("success", f"Change detected ({change_pct:.2f}% of area) after {checks} checks")
        if params.get("notify"):
            try:
                shot_region = None if params.get("full_screenshot") else region
                _send_discord(ctx, params, params.get("message", ""), bool(params.get("screenshot", True)),
                              shot_region)
            except Exception as e:
                ctx.log("error", f"Discord notification failed: {e}")
        return ActionResult(True, "changed", "", {"change_percent": round(change_pct, 2)})
