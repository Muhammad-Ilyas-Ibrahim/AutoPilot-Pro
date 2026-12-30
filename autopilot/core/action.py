"""Action plugin API.

Every node type is an :class:`Action` subclass registered with ``@register``.
An action declares its settings as a list of :class:`Field` objects; the UI
builds the property inspector from that schema automatically, so adding a new
action never requires UI code.
"""
from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Any, Dict, List, Optional, Sequence, Tuple, Type

# --------------------------------------------------------------------- fields

TAB_GENERAL = "General"
TAB_ADVANCED = "Advanced"
TAB_ERRORS = "Error Handling"


@dataclass
class Field:
    """Describes one configurable parameter of an action.

    kind: text | multiline | int | float | duration | bool | choice | slider |
          image | region | point | chrome_profile | workflow | conditions |
          hotkey | webhook | file | folder | info
    visible_if: {param_key: [allowed values]} - field shown only when every
          referenced param currently holds one of the allowed values.
    disabled_options: {choice value: reason} - options listed but not selectable
          on this operating system (e.g. PyDirectInput on macOS).
    """
    key: str
    label: str
    kind: str = "text"
    default: Any = None
    tab: str = TAB_GENERAL
    help: str = ""
    options: Sequence[Tuple[Any, str]] = ()
    minimum: float = 0
    maximum: float = 1_000_000
    step: float = 1
    decimals: int = 1
    suffix: str = ""
    placeholder: str = ""
    visible_if: Dict[str, Sequence[Any]] = dc_field(default_factory=dict)
    section: str = ""
    disabled_options: Dict[Any, str] = dc_field(default_factory=dict)

    def is_visible(self, params: Dict) -> bool:
        for k, allowed in self.visible_if.items():
            if params.get(k) not in allowed:
                return False
        return True


# -------------------------------------------------------------------- results

@dataclass
class ActionResult:
    ok: bool = True
    port: Optional[str] = None          # explicit output port, else success/failure port
    message: str = ""
    data: Dict = dc_field(default_factory=dict)

    @classmethod
    def success(cls, message: str = "", port: Optional[str] = None, **data) -> "ActionResult":
        return cls(True, port, message, data)

    @classmethod
    def failure(cls, message: str = "", port: Optional[str] = None, **data) -> "ActionResult":
        return cls(False, port, message, data)


# ------------------------------------------------------------- failure policy

FAILURE_POLICIES = [
    ("branch", "Follow the failure branch (stop if not connected)"),
    ("continue", "Ignore and continue on the success path"),
    ("stop_fail", "Stop the workflow (mark as failed)"),
    ("stop_ok", "Stop the workflow (mark as completed)"),
    ("run_workflow", "Run another workflow, then stop"),
]
EXCEPTION_POLICIES = [("same", "Same as failure")] + FAILURE_POLICIES


def common_fields() -> List[Field]:
    """Fields every executable action gets (timing + error handling)."""
    return [
        Field("delay_before", "Delay before action", "duration", 0.0, TAB_ADVANCED,
              "Wait this long before the action starts.", section="Timing"),
        Field("delay_after", "Delay after action", "duration", 0.0, TAB_ADVANCED,
              "Wait this long after the action completes successfully.", section="Timing"),
        Field("retries", "Retry attempts", "int", 0, TAB_ERRORS,
              "How many extra attempts to make when the action fails or raises an error.",
              maximum=1000, section="Retry"),
        Field("retry_delay", "Delay between retries", "duration", 2.0, TAB_ERRORS, section="Retry"),
        Field("on_failure", "When the action fails", "choice", "branch", TAB_ERRORS,
              "Applies after all retry attempts are used up.", options=FAILURE_POLICIES,
              section="Outcome"),
        Field("on_exception", "When an error / exception occurs", "choice", "same", TAB_ERRORS,
              options=EXCEPTION_POLICIES, section="Outcome"),
        Field("fallback_workflow", "Workflow to run", "workflow", "", TAB_ERRORS,
              visible_if={"on_failure": ["run_workflow"]}, section="Outcome"),
        Field("notify_on_failure", "Send a Discord alert on failure", "bool", False, TAB_ERRORS,
              section="Alert"),
        Field("notify_message", "Alert message", "multiline",
              "Workflow **{workflow}** failed at step *{node}*: {last_error}", TAB_ERRORS,
              "Placeholders: {workflow} {node} {last_error} {time} {date}",
              visible_if={"notify_on_failure": [True]}, section="Alert"),
        Field("notify_screenshot", "Attach a screenshot", "bool", True, TAB_ERRORS,
              visible_if={"notify_on_failure": [True]}, section="Alert"),
        Field("notify_webhook", "Webhook URL (blank = default)", "webhook", "", TAB_ERRORS,
              visible_if={"notify_on_failure": [True]}, section="Alert"),
    ]


# ---------------------------------------------------------------- base class

class Action:
    type_id: str = ""
    name: str = ""
    category: str = "General"
    icon: str = "box"
    color: str = "#5B6B85"
    description: str = ""
    shape: str = "card"                 # "card" or "pill"
    fields: List[Field] = []
    outputs: List[Tuple[str, str]] = [("success", "Next"), ("failure", "Fail")]
    success_port: str = "success"
    failure_port: str = "failure"
    error_handling: bool = True         # gets common timing / error fields
    testable: bool = True               # may be run alone from the inspector
    branching: bool = False             # every output is a real branch (labels always shown)

    # -- schema helpers ----------------------------------------------------
    @classmethod
    def all_fields(cls) -> List[Field]:
        return list(cls.fields) + (common_fields() if cls.error_handling else [])

    @classmethod
    def defaults(cls) -> Dict:
        return {f.key: f.default for f in cls.all_fields() if f.kind != "info"}

    @classmethod
    def with_defaults(cls, params: Dict) -> Dict:
        merged = cls.defaults()
        merged.update(params or {})
        return merged

    @classmethod
    def port_label(cls, port: str) -> str:
        for p, label in cls.outputs:
            if p == port:
                return label
        return port

    @classmethod
    def summary(cls, params: Dict) -> str:
        """One-line subtitle shown on the canvas node."""
        return cls.description

    # -- execution ---------------------------------------------------------
    def execute(self, ctx, params: Dict) -> ActionResult:  # pragma: no cover - abstract
        raise NotImplementedError


# ------------------------------------------------------------------ registry

_REGISTRY: Dict[str, Type[Action]] = {}
CATEGORY_ORDER = ["Flow", "Browser", "Vision", "Input", "Notify", "System", "Data"]


def register(cls: Type[Action]) -> Type[Action]:
    if not cls.type_id:
        raise ValueError(f"{cls.__name__} has no type_id")
    _REGISTRY[cls.type_id] = cls
    return cls


def get_action(type_id: str) -> Optional[Type[Action]]:
    return _REGISTRY.get(type_id)


def all_actions() -> List[Type[Action]]:
    def order(a: Type[Action]):
        cat = CATEGORY_ORDER.index(a.category) if a.category in CATEGORY_ORDER else 99
        return (cat, a.name)
    return sorted(_REGISTRY.values(), key=order)


def short(text: str, n: int = 34) -> str:
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= n else text[: n - 1] + "…"
