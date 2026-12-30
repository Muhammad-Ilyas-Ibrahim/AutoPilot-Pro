"""Condition evaluation shared by the If Condition action (and anything else)."""
from __future__ import annotations

import datetime as dt
from typing import Dict, List

from ..services import storage

CONDITION_TYPES = [
    ("image_visible", "Image is visible on screen"),
    ("image_not_visible", "Image is NOT visible on screen"),
    ("last_result", "Previous action result"),
    ("variable", "Variable comparison"),
    ("time_between", "Current time is between"),
    ("weekday", "Today is one of"),
]

OPERATORS = [
    ("==", "equals"), ("!=", "does not equal"), (">", "greater than"), ("<", "less than"),
    (">=", "at least"), ("<=", "at most"), ("contains", "contains"),
    ("empty", "is empty"), ("not_empty", "is not empty"),
]


def default_condition(ctype: str = "image_visible") -> Dict:
    return {"type": ctype, "image": "", "confidence": 85, "var": "", "op": "==", "value": "",
            "expect": True, "start": "09:00", "end": "17:00", "days": [0, 1, 2, 3, 4]}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _compare(left, op: str, right) -> bool:
    if op == "empty":
        return left in (None, "", [], {})
    if op == "not_empty":
        return left not in (None, "", [], {})
    if op == "contains":
        return str(right).lower() in str(left).lower()
    ln, rn = _num(left), _num(right)
    if ln is not None and rn is not None:
        left, right = ln, rn
    else:
        left, right = str(left).strip().lower(), str(right).strip().lower()
        if left in ("true", "false") or right in ("true", "false"):
            pass
    try:
        return {"==": left == right, "!=": left != right, ">": left > right, "<": left < right,
                ">=": left >= right, "<=": left <= right}[op]
    except TypeError:
        return False


def describe(c: Dict) -> str:
    t = c.get("type")
    if t in ("image_visible", "image_not_visible"):
        img = c.get("image") or "no image"
        return ("Visible: " if t == "image_visible" else "Not visible: ") + img.split("\\")[-1][:22]
    if t == "last_result":
        return "Previous action " + ("succeeded" if c.get("expect", True) else "failed")
    if t == "variable":
        return f"{c.get('var') or '?'} {c.get('op')} {c.get('value')}"
    if t == "time_between":
        return f"Time {c.get('start')}–{c.get('end')}"
    if t == "weekday":
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        return "Day in " + ",".join(names[d] for d in c.get("days", []))
    return t or "?"


def evaluate(ctx, c: Dict) -> bool:
    t = c.get("type")
    if t in ("image_visible", "image_not_visible"):
        from ..services import vision
        path = storage.asset_path(c.get("image", ""))
        if not path:
            raise ValueError("Condition has no reference image")
        found = vision.locate(str(path), float(c.get("confidence", 85)) / 100.0) is not None
        return found if t == "image_visible" else not found
    if t == "last_result":
        return bool(ctx.last_result) == bool(c.get("expect", True))
    if t == "variable":
        name = c.get("var", "")
        left = ctx.vars.get(name, ctx.builtins().get(name))
        return _compare(left, c.get("op", "=="), ctx.render(c.get("value", "")))
    if t == "time_between":
        from ..services.scheduler import _hm
        now = dt.datetime.now().time()
        s, e = _hm(c.get("start", "00:00")), _hm(c.get("end", "23:59"))
        return (s <= now <= e) if s <= e else (now >= s or now <= e)
    if t == "weekday":
        return dt.datetime.now().weekday() in c.get("days", [])
    raise ValueError(f"Unknown condition type: {t}")


def evaluate_all(ctx, conditions: List[Dict], combine: str = "all") -> bool:
    if not conditions:
        return True
    results = []
    for c in conditions:
        ok = evaluate(ctx, c)
        results.append(ok)
        if combine == "all" and not ok:
            return False
        if combine == "any" and ok:
            return True
    return all(results) if combine == "all" else any(results)
