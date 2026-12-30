"""Workflow engine: graph walking, retries, failure policies, stop/pause, sub-workflows."""
import threading
import time

from conftest import build, chain, run

from autopilot.core.action import ActionResult, register, Action
from autopilot.core.engine import COMPLETED, FAILED, STOPPED, WorkflowEngine
from autopilot.core.workflow import Node


@register
class _FlakyAction(Action):
    """Test-only action: fails until it has been called ``succeed_on`` times."""
    type_id = "_test_flaky"
    name = "Flaky"
    calls = 0

    def execute(self, ctx, params):
        type(self).calls += 1
        if params.get("raise"):
            raise RuntimeError("boom")
        if type(self).calls >= int(params.get("succeed_on", 1)):
            return ActionResult.success("ok", value=type(self).calls)
        return ActionResult.failure("not yet")


def _flaky(**params):
    _FlakyAction.calls = 0
    return ("_test_flaky", {"retry_delay": 0, **params})


def test_linear_flow_with_variables():
    wf, ids = build(("start", {}), ("set_var", {"name": "n", "value": "5"}),
                    ("set_var", {"name": "n", "op": "increment", "value": "2"}),
                    ("if", {"conditions": [{"type": "variable", "var": "n", "op": "==", "value": "7"}]}),
                    ("end", {}))
    chain(wf, ids)
    s, rec = run(wf)
    assert s.status == COMPLETED, rec.logs
    assert s.actions == 2          # flow nodes (If) are not counted as actions


def test_false_branch_without_edge_completes():
    wf, ids = build(("start", {}), ("if", {"conditions": [{"type": "variable", "var": "x", "op": "==", "value": "1"}]}))
    chain(wf, ids)
    s, _ = run(wf)
    assert s.status == COMPLETED


def test_no_start_node_fails():
    wf, _ = build(("set_var", {"name": "a", "value": "1"}))
    s, _ = run(wf)
    assert s.status == FAILED and "Start" in s.message


def test_unknown_action_type_fails():
    wf, ids = build(("start", {}), ("does_not_exist", {}))
    chain(wf, ids, {0: "next"})
    s, _ = run(wf)
    assert s.status == FAILED and "Unknown action" in s.message


def test_disabled_node_is_skipped(recorder):
    wf, ids = build(("start", {}), ("set_var", {"name": "a", "value": "1"}), ("end", {}))
    chain(wf, ids)
    wf.nodes[ids[1]].enabled = False
    s, rec = run(wf, recorder)
    assert s.status == COMPLETED
    assert (ids[1], "skipped") in rec.states


def test_node_retries_then_succeeds():
    wf, ids = build(("start", {}), _flaky(succeed_on=3, retries=5), ("end", {}))
    chain(wf, ids)
    s, _ = run(wf)
    assert s.status == COMPLETED
    assert s.retries == 2 and _FlakyAction.calls == 3


def test_failure_without_branch_fails_run():
    wf, ids = build(("start", {}), _flaky(succeed_on=99), ("end", {}))
    chain(wf, ids)
    s, _ = run(wf)
    assert s.status == FAILED and s.message == "not yet"


def test_failure_policies():
    wf, ids = build(("start", {}), _flaky(succeed_on=99), ("end", {}))
    chain(wf, ids)
    bad = wf.nodes[ids[1]]

    bad.params["on_failure"] = "continue"
    assert run(wf)[0].status == COMPLETED

    bad.params["on_failure"] = "stop_ok"
    assert run(wf)[0].status == COMPLETED

    bad.params["on_failure"] = "stop_fail"
    assert run(wf)[0].status == FAILED

    bad.params["on_failure"] = "branch"
    stop = wf.add_node(Node(id="stop_ok", type="stop", params={"status": "Completed"}))
    wf.connect(bad.id, "failure", stop.id)
    assert run(wf)[0].status == COMPLETED


def test_exception_policy_overrides_failure_policy():
    wf, ids = build(("start", {}), _flaky(**{"raise": True, "on_failure": "continue",
                                              "on_exception": "stop_fail"}), ("end", {}))
    chain(wf, ids)
    s, _ = run(wf)
    assert s.status == FAILED and "boom" in s.message and s.errors == 1


def test_retry_node_loops_then_gives_up():
    wf, ids = build(("start", {}), ("set_var", {"name": "i", "op": "increment", "value": "1"}),
                    ("retry", {"max_attempts": 3, "delay": 0}), ("end", {}))
    chain(wf, ids[:3])
    wf.connect(ids[2], "again", ids[1])
    wf.connect(ids[2], "exhausted", ids[3])
    s, rec = run(wf)
    assert s.status == COMPLETED
    assert any("i = 4" in m for m in rec.messages("debug")), rec.logs


def test_condition_error_fails_instead_of_taking_no_branch():
    wf, ids = build(("start", {}), ("if", {"conditions": [{"type": "image_visible", "image": "missing.png"}]}),
                    ("end", {}))
    wf.connect(ids[0], "next", ids[1])
    wf.connect(ids[1], "false", ids[2])
    s, _ = run(wf)
    assert s.status == FAILED


def test_stop_node_statuses():
    for status, expected in (("Completed", COMPLETED), ("Failed", FAILED), ("Stopped", STOPPED)):
        wf, ids = build(("start", {}), ("stop", {"status": status, "message": "bye {workflow}"}))
        chain(wf, ids, {0: "next"})
        s, rec = run(wf)
        assert s.status == expected, status
        assert "bye test" in rec.messages()


def test_result_data_becomes_variables():
    wf, ids = build(("start", {}), _flaky(), ("if", {"conditions": [
        {"type": "variable", "var": "value", "op": "==", "value": "1"},
        {"type": "last_result", "expect": True}]}), ("end", {}))
    chain(wf, ids)
    assert run(wf)[0].status == COMPLETED


def test_sub_workflow(repo):
    child, cids = build(("start", {}), ("set_var", {"name": "from_child", "value": "yes"}), ("end", {}))
    child.name = "Child"
    chain(child, cids)
    repo.save(child)
    parent, pids = build(("start", {}), ("run_workflow", {"workflow": child.id}),
                         ("if", {"conditions": [{"type": "variable", "var": "from_child", "op": "==",
                                                 "value": "yes"}]}), ("end", {}))
    chain(parent, pids)
    s, rec = run(parent, repo=repo)
    assert s.status == COMPLETED, rec.logs
    assert any("Entering workflow: Child" in m for m in rec.messages())


def test_missing_sub_workflow_fails(repo):
    wf, ids = build(("start", {}), ("run_workflow", {"workflow": "nope"}), ("end", {}))
    chain(wf, ids)
    assert run(wf, repo=repo)[0].status == FAILED


def test_recursive_sub_workflow_is_bounded(repo):
    wf, ids = build(("start", {}), ("run_workflow", {}), ("end", {}))
    wf.nodes[ids[1]].params["workflow"] = wf.id
    chain(wf, ids)
    repo.save(wf)
    s, _ = run(wf, repo=repo)
    assert s.status == FAILED


def test_stop_and_pause_from_another_thread(recorder):
    wf, ids = build(("start", {}), ("wait", {"seconds": 30}), ("end", {}))
    chain(wf, ids)
    eng = WorkflowEngine(wf, {"step_delay": 0}, recorder)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("s", eng.run()))
    t.start()
    time.sleep(0.3)
    eng.pause()
    assert eng.paused and "Paused" in recorder.statuses
    eng.resume()
    assert not eng.paused
    eng.stop()
    t.join(5)
    assert not t.is_alive()
    assert out["s"].status == STOPPED


def test_run_single_node():
    wf, ids = build(("start", {}), ("set_var", {"name": "a", "value": "1"}))
    eng = WorkflowEngine(wf, {"step_delay": 0})
    s = eng.run_single(wf.nodes[ids[1]])
    assert s.status == COMPLETED and eng.ctx.vars["a"] == 1


def test_summary_serialises():
    wf, ids = build(("start", {}), ("end", {}))
    chain(wf, ids, {0: "next"})
    d = run(wf)[0].to_dict()
    assert d["status"] == COMPLETED and d["workflow_id"] == wf.id and isinstance(d["logs"], list)
