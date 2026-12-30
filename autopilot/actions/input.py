"""Keyboard and mouse actions."""
from __future__ import annotations

from .. import compat
from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register, short
from ..services import input_control as ic


@register
class TypeTextAction(Action):
    type_id = "type_text"
    name = "Type Text"
    category = "Input"
    icon = "type"
    color = "#0E9F9A"
    description = "Type into the focused field"
    outputs = [("success", "Next"), ("failure", "Fail")]
    fields = [
        Field("text", "Text to type", "multiline", "", placeholder="Text… ({date}, {time} and variables allowed)"),
        Field("engine", "Typing engine", "choice", "pyautogui", options=ic.TYPE_ENGINES,
              help="PyDirectInput sends hardware scan codes - use it where PyAutoGUI is ignored.",
              disabled_options=ic.UNAVAILABLE),
        Field("interval", "Delay between keystrokes", "float", 0.03, minimum=0, maximum=5, step=0.01,
              decimals=3, suffix=" s", visible_if={"engine": ["pyautogui", "pydirectinput"]}),
        Field("clear_first", f"Clear existing text first ({compat.MOD_LABEL}+A, Delete)", "bool", False),
        Field("press_enter", "Press Enter after typing", "bool", False),
        Field("expand", "Expand {placeholders}", "bool", True, TAB_ADVANCED),
    ]

    @classmethod
    def summary(cls, p):
        t = p.get("text") or "(empty)"
        return f"“{short(t, 26)}”" + (" ⏎" if p.get("press_enter") else "")

    def execute(self, ctx, params):
        engine = params.get("engine", "pyautogui")
        if not ic.available(engine):
            ctx.log("warning", f"{ic.UNAVAILABLE[engine]} Typing with PyAutoGUI instead.")
            engine = "pyautogui"
        text = params.get("text", "")
        if params.get("expand", True):
            text = ctx.render(text)
        key_engine = "pyautogui" if engine == "clipboard" else engine
        if params.get("clear_first"):
            ic.hotkey([compat.MOD, "a"], key_engine)
            ic.press("delete", engine=key_engine)
        ic.type_text(text, engine, float(params.get("interval") or 0), check=ctx.check)
        if params.get("press_enter"):
            ic.press("enter", engine=key_engine)
        return ActionResult.success(f"Typed {len(text)} characters")


@register
class HotkeyAction(Action):
    type_id = "hotkey"
    name = "Press Keys"
    category = "Input"
    icon = "keyboard"
    color = "#0E9F9A"
    description = "Press a key or shortcut"
    outputs = [("success", "Next"), ("failure", "Fail")]
    fields = [
        Field("keys", "Key / shortcut", "hotkey", "enter",
              help=("Examples: enter, tab, cmd+l, cmd+q, cmd+shift+t, option+tab" if compat.IS_MAC else
                    "Examples: enter, tab, ctrl+l, alt+f4, ctrl+shift+t, win+d")),
        Field("presses", "Repeat", "int", 1, minimum=1, maximum=500, suffix=" ×"),
        Field("interval", "Delay between presses", "duration", 0.1),
        Field("engine", "Keyboard engine", "choice", "pyautogui", options=ic.ENGINES,
              disabled_options=ic.UNAVAILABLE),
    ]

    @classmethod
    def summary(cls, p):
        n = int(p.get("presses") or 1)
        return (p.get("keys") or "?").upper() + (f" × {n}" if n > 1 else "")

    def execute(self, ctx, params):
        keys = ic.parse_keys(params.get("keys", ""))
        if not keys:
            raise ValueError("No key specified")
        n = int(params.get("presses") or 1)
        for i in range(n):
            ctx.check()
            if len(keys) == 1:
                ic.press(keys[0], 1, engine=params.get("engine", "pyautogui"))
            else:
                ic.hotkey(keys, params.get("engine", "pyautogui"))
            if i < n - 1:
                ctx.sleep(float(params.get("interval") or 0))
        return ActionResult.success(f"Pressed {'+'.join(keys)}" + (f" × {n}" if n > 1 else ""))


MOUSE_OPS = [("click", "Click"), ("move", "Move"), ("scroll", "Scroll"), ("drag", "Drag")]


@register
class MouseAction(Action):
    type_id = "mouse"
    name = "Mouse Action"
    category = "Input"
    icon = "mouse"
    color = "#0891B2"
    description = "Click, move, scroll or drag at a position"
    fields = [
        Field("op", "Operation", "choice", "click", options=MOUSE_OPS),
        Field("point", "Position", "point", None,
              help="Blank = current mouse position. Use 'Pick' to choose on screen."),
        Field("button", "Mouse button", "choice", "left",
              options=[("left", "Left"), ("right", "Right"), ("middle", "Middle")],
              visible_if={"op": ["click", "drag"]}),
        Field("clicks", "Click type", "choice", 1, options=[(1, "Single"), (2, "Double"), (3, "Triple")],
              visible_if={"op": ["click"]}),
        Field("scroll", "Scroll amount (+up / −down)", "int", -5, minimum=-10000, maximum=10000,
              visible_if={"op": ["scroll"]}),
        Field("point2", "Drag to", "point", None, visible_if={"op": ["drag"]}),
        Field("duration", "Movement time", "duration", 0.3),
        Field("engine", "Mouse engine", "choice", "pyautogui", TAB_ADVANCED, options=ic.ENGINES,
              disabled_options=ic.UNAVAILABLE),
    ]

    @classmethod
    def summary(cls, p):
        pt = p.get("point")
        where = f"({pt[0]}, {pt[1]})" if pt else "at cursor"
        return f"{dict(MOUSE_OPS).get(p.get('op'), 'Click')} {where}"

    def execute(self, ctx, params):
        op = params.get("op", "click")
        pt = params.get("point") or None
        x, y = (pt[0], pt[1]) if pt else (None, None)
        engine = params.get("engine", "pyautogui")
        dur = float(params.get("duration") or 0)
        if op == "click":
            ic.click(x, y, params.get("button", "left"), int(params.get("clicks") or 1), engine, dur)
            return ActionResult.success("Clicked" + (f" at ({x}, {y})" if pt else ""))
        if op == "move":
            if not pt:
                raise ValueError("No position set")
            ic.move(x, y, dur, engine)
            return ActionResult.success(f"Moved to ({x}, {y})")
        if op == "scroll":
            ic.scroll(int(params.get("scroll") or 0), x, y)
            return ActionResult.success(f"Scrolled {params.get('scroll')}")
        if op == "drag":
            p2 = params.get("point2")
            if not pt or not p2:
                raise ValueError("Drag needs a start and end position")
            ic.drag(x, y, p2[0], p2[1], dur or 0.5, params.get("button", "left"), engine)
            return ActionResult.success(f"Dragged to ({p2[0]}, {p2[1]})")
        raise ValueError(f"Unknown mouse operation: {op}")
