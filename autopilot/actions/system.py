"""System and data actions: screenshot, run program, log, set variable."""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time

from .. import compat
from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register, short


@register
class ScreenshotAction(Action):
    type_id = "screenshot"
    name = "Take Screenshot"
    category = "System"
    icon = "camera"
    color = "#0284C7"
    description = "Capture the screen to a file"
    fields = [
        Field("region", "Area (blank = all screens)", "region", None),
        Field("folder", "Save to folder", "folder", "", help="Blank = AutoPilot's captures folder."),
        Field("prefix", "File name prefix", "text", "screenshot"),
    ]

    @classmethod
    def summary(cls, p):
        return "Screen area" if p.get("region") else "Entire screen"

    def execute(self, ctx, params):
        from ..services import vision
        reg = params.get("region")
        path = vision.save_screenshot(ctx.render(params.get("prefix") or "screenshot"),
                                      tuple(reg) if reg else None, params.get("folder") or None)
        ctx.last_screenshot = path
        return ActionResult.success(f"Screenshot saved: {path}", last_screenshot=path)


@register
class RunProgramAction(Action):
    type_id = "run_program"
    name = "Run Program"
    category = "System"
    icon = "terminal"
    color = "#475467"
    description = "Start an application or command"
    fields = [
        Field("program", "Program / file", "file", "",
              placeholder="/Applications/App.app" if compat.IS_MAC else r"C:\Path\app.exe"),
        Field("arguments", "Arguments", "text", ""),
        Field("cwd", "Working folder", "folder", "", TAB_ADVANCED),
        Field("wait", "Wait for it to exit", "bool", False),
        Field("timeout", "Exit timeout", "duration", 60.0, visible_if={"wait": [True]}),
        Field("fail_nonzero", "Fail on non-zero exit code", "bool", True, visible_if={"wait": [True]}),
        Field("shell", "Run through the command shell", "bool", False, TAB_ADVANCED),
    ]

    @classmethod
    def summary(cls, p):
        prog = p.get("program") or "No program"
        if compat.IS_MAC:
            return short(prog.rstrip("/").split("/")[-1], 30)
        return short(prog.split("\\")[-1], 30)

    def execute(self, ctx, params):
        prog = ctx.render(params.get("program", "")).strip()
        if not prog:
            raise ValueError("No program specified")
        args = ctx.render(params.get("arguments", ""))
        cwd = params.get("cwd") or None
        if sys.platform == "darwin" and prog.rstrip("/").endswith(".app") and not params.get("shell"):
            # An app bundle is a folder: start it through LaunchServices (-W waits for it to quit).
            cmd = ["open"] + (["-W"] if params.get("wait") else []) + ["-a", prog]
            if args:
                cmd += ["--args"] + shlex.split(args)
            proc = subprocess.Popen(cmd, cwd=cwd)
        elif params.get("shell"):
            proc = subprocess.Popen(f'"{prog}" {args}', shell=True, cwd=cwd)
        else:
            cmd = [prog] + (shlex.split(args, posix=not compat.IS_WINDOWS) if args else [])
            try:
                proc = subprocess.Popen(cmd, cwd=cwd)
            except OSError:
                if compat.IS_WINDOWS:
                    os.startfile(prog)   # documents, shortcuts, URLs
                else:
                    subprocess.Popen(["open" if compat.IS_MAC else "xdg-open", prog])
                return ActionResult.success(f"Opened {prog}")
        if not params.get("wait"):
            return ActionResult.success(f"Started {prog}")
        deadline = time.time() + float(params.get("timeout") or 60)
        while proc.poll() is None:
            if time.time() > deadline:
                return ActionResult.failure("Program did not exit in time")
            ctx.sleep(0.2)
        code = proc.returncode
        ctx.vars["exit_code"] = code
        if code != 0 and params.get("fail_nonzero", True):
            return ActionResult.failure(f"Program exited with code {code}")
        return ActionResult.success(f"Program exited with code {code}")


@register
class LogAction(Action):
    type_id = "log"
    name = "Log Message"
    category = "Data"
    icon = "message"
    color = "#64748B"
    description = "Write a line to the execution log"
    outputs = [("success", "Next")]
    fields = [
        Field("message", "Message", "multiline", "", placeholder="Supports {variables}"),
        Field("level", "Level", "choice", "info",
              options=[("info", "Info"), ("success", "Success"), ("warning", "Warning"), ("error", "Error")]),
    ]

    @classmethod
    def summary(cls, p):
        return short(p.get("message") or "(empty)", 30)

    def execute(self, ctx, params):
        ctx.log(params.get("level", "info"), ctx.render(params.get("message", "")))
        return ActionResult.success()


@register
class SetVariableAction(Action):
    type_id = "set_var"
    name = "Set Variable"
    category = "Data"
    icon = "variable"
    color = "#64748B"
    description = "Store a value for later steps"
    outputs = [("success", "Next")]
    fields = [
        Field("name", "Variable name", "text", "counter", placeholder="my_variable"),
        Field("op", "Operation", "choice", "set",
              options=[("set", "Set to value"), ("increment", "Increase by"), ("decrement", "Decrease by"),
                       ("append", "Append text")]),
        Field("value", "Value", "text", "0", help="Use {other_var} to reference variables."),
    ]

    @classmethod
    def summary(cls, p):
        sym = {"set": "=", "increment": "+=", "decrement": "-=", "append": "&="}.get(p.get("op"), "=")
        return f"{p.get('name')} {sym} {short(str(p.get('value')), 18)}"

    def execute(self, ctx, params):
        name = (params.get("name") or "").strip()
        if not name:
            raise ValueError("Variable name is empty")
        value = ctx.render(str(params.get("value", "")))
        op = params.get("op", "set")
        cur = ctx.vars.get(name)

        def num(v):
            try:
                f = float(v)
                return int(f) if f.is_integer() else f
            except (TypeError, ValueError):
                return 0
        if op == "increment":
            value = num(cur) + num(value)
        elif op == "decrement":
            value = num(cur) - num(value)
        elif op == "append":
            value = f"{cur or ''}{value}"
        else:
            n = num(value) if str(value).strip().lstrip("-").replace(".", "", 1).isdigit() else None
            value = n if n is not None else value
        ctx.vars[name] = value
        ctx.debug(f"{name} = {value!r}")
        return ActionResult.success()
