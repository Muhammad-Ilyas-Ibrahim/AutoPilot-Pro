"""Workflow model, run context, conditions and the action registry."""
import datetime as dt
import time

import pytest

from autopilot.actions import conditions as C
from autopilot.core.action import all_actions, get_action, short
from autopilot.core.context import RunContext, StopRequested
from autopilot.core.workflow import Node, Workflow, new_workflow


def ctx(**vars):
    c = RunContext(Workflow(name="WF"), {"discord_webhook": "https://default"}, lambda *a: None)
    c.vars.update(vars)
    return c


# ------------------------------------------------------------------ workflow
def test_new_workflow_has_start_and_end():
    wf = new_workflow("Demo")
    types = sorted(n.type for n in wf.nodes.values())
    assert types == ["end", "start"] and len(wf.edges) == 1
    assert wf.next_node(wf.start_node().id, "next").type == "end"


def test_connect_rules():
    wf = Workflow()
    a = wf.add_node(Node(id="a", type="start"))
    b = wf.add_node(Node(id="b", type="end"))
    c = wf.add_node(Node(id="c", type="end"))
    assert wf.connect("a", "next", "a") is None           # no self loops
    assert wf.connect("a", "next", "zz") is None          # unknown target
    wf.connect(a.id, "next", b.id)
    wf.connect(a.id, "next", c.id)                         # one edge per output port
    assert [e.target for e in wf.edges] == ["c"]
    assert [e.source for e in wf.incoming("c")] == ["a"]
    wf.remove_node("c")
    assert wf.edges == []


def test_roundtrip_and_clone():
    wf = new_workflow("Round")
    wf.nodes[wf.start_node().id].params = {"x": [1, 2]}
    wf2 = Workflow.from_dict(wf.to_dict())
    assert wf2.to_dict() == wf.to_dict()
    c = wf.clone(new_identity=True)
    assert c.id != wf.id and c.name == wf.name
    c.nodes[c.start_node().id].params["x"].append(3)
    assert wf.nodes[wf.start_node().id].params["x"] == [1, 2]    # deep copy


def test_from_dict_drops_dangling_edges():
    d = new_workflow().to_dict()
    d["edges"].append({"id": "e", "source": "ghost", "port": "next", "target": "ghost2"})
    assert len(Workflow.from_dict(d).edges) == 1


# ------------------------------------------------------------------- context
def test_render_placeholders():
    c = ctx(name="Ada", count=3)
    assert c.render("Hi {name}, {count} left in {workflow}") == "Hi Ada, 3 left in WF"
    assert c.render("{unknown} stays") == "{unknown} stays"
    assert c.render(42) == 42
    assert c.render("{date}") == dt.date.today().isoformat()


def test_webhook_override():
    c = ctx()
    assert c.webhook() == "https://default"
    assert c.webhook("  https://other ") == "https://other"


def test_sleep_and_stop():
    c = ctx()
    t = time.time()
    c.sleep(0.1)
    assert time.time() - t >= 0.09
    c.stop_event.set()
    with pytest.raises(StopRequested):
        c.sleep(5)


# ---------------------------------------------------------------- conditions
@pytest.mark.parametrize("left,op,right,expected", [
    (5, "==", "5", True), ("5.0", "==", "5", True), (3, ">", "2", True), (3, "<=", "2", False),
    ("Hello", "==", "hello", True), ("abc", "!=", "abd", True), ("Meeting joined", "contains", "JOIN", True),
    ("", "empty", "", True), (None, "empty", "", True), ("x", "not_empty", "", True),
    ("b", ">", "a", True), ("10", ">", "9", True),        # numeric when both are numbers
])
def test_compare(left, op, right, expected):
    assert C._compare(left, op, right) is expected


def test_variable_condition_renders_value():
    c = ctx(a=4, b=4)
    assert C.evaluate(c, {"type": "variable", "var": "a", "op": "==", "value": "{b}"})


def test_last_result_condition():
    c = ctx()
    c.last_result = False
    assert C.evaluate(c, {"type": "last_result", "expect": False})
    assert not C.evaluate(c, {"type": "last_result", "expect": True})


def test_weekday_and_time_conditions():
    today = dt.datetime.now().weekday()
    assert C.evaluate(ctx(), {"type": "weekday", "days": [today]})
    assert not C.evaluate(ctx(), {"type": "weekday", "days": [(today + 1) % 7]})
    assert C.evaluate(ctx(), {"type": "time_between", "start": "00:00", "end": "23:59"})


def test_combine_all_any():
    t = {"type": "last_result", "expect": True}
    f = {"type": "last_result", "expect": False}
    c = ctx()
    c.last_result = True
    assert C.evaluate_all(c, [t, t], "all")
    assert not C.evaluate_all(c, [t, f], "all")
    assert C.evaluate_all(c, [f, t], "any")
    assert C.evaluate_all(c, [], "all")


def test_bad_conditions_raise():
    with pytest.raises(ValueError):
        C.evaluate(ctx(), {"type": "image_visible", "image": ""})
    with pytest.raises(ValueError):
        C.evaluate(ctx(), {"type": "nonsense"})


def test_describe_conditions():
    assert C.describe({"type": "variable", "var": "x", "op": ">", "value": 2}) == "x > 2"
    assert C.describe({"type": "weekday", "days": [0, 4]}) == "Day in Mon,Fri"
    assert C.describe(C.default_condition("last_result")).startswith("Previous action")


# ---------------------------------------------------------- action registry
EXPECTED_ACTIONS = {"start", "end", "wait", "if", "retry", "run_workflow", "stop", "open_url",
                    "find_widget", "monitor", "type_text", "hotkey", "mouse", "discord",
                    "screenshot", "run_program", "log", "set_var"}


def test_all_actions_registered():
    ids = {a.type_id for a in all_actions()}
    assert EXPECTED_ACTIONS <= ids


@pytest.mark.parametrize("type_id", sorted(EXPECTED_ACTIONS))
def test_action_schema_is_consistent(type_id):
    cls = get_action(type_id)
    assert cls.name and cls.icon and cls.color.startswith("#")
    keys = [f.key for f in cls.all_fields() if f.kind != "info"]
    assert len(keys) == len(set(keys)), f"duplicate field keys in {type_id}"
    defaults = cls.defaults()
    for f in cls.all_fields():
        if f.options and f.kind == "choice":
            assert defaults[f.key] in [o[0] for o in f.options], (type_id, f.key)
        for dep in f.visible_if:
            assert dep in defaults, (type_id, f.key, dep)
    ports = [p for p, _ in cls.outputs]
    if ports:
        assert cls.success_port in ports
    assert isinstance(cls.summary(defaults), str)


def test_short():
    assert short("abc", 5) == "abc"
    assert short("a\nlong text here", 8) == "a long …"
