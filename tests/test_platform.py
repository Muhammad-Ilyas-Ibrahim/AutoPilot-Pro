"""Windows / macOS differences.

macOS behaviour is simulated (sys.platform and the unavailable-engine table are
patched), so these tests run on any system - and on Windows they also check that
nothing changed there.
"""
import plistlib
import sys

import pytest
from PIL import Image

from conftest import build, chain

from autopilot import compat, paths
from autopilot.core.action import get_action
from autopilot.core.engine import COMPLETED, WorkflowEngine
from autopilot.services import browser, input_control as ic, startup, vision

MAC_UNAVAILABLE = {"pydirectinput": compat.windows_only("PyDirectInput")}


@pytest.fixture
def as_mac(monkeypatch):
    """Make the input layer behave as it does on macOS."""
    monkeypatch.setattr(ic, "UNAVAILABLE", dict(MAC_UNAVAILABLE))
    monkeypatch.setattr(ic, "_warned", set())


class FakeInput:
    KEYBOARD_MAPPING = {}

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def rec(*a, **k):
            self.calls.append((name,) + a)
        return rec


@pytest.fixture
def fakes(monkeypatch):
    pag, pdi = FakeInput(), FakeInput()
    monkeypatch.setattr(ic, "_pag", lambda: pag)
    monkeypatch.setattr(ic, "_pdi", lambda: pdi)
    monkeypatch.setattr(ic.time, "sleep", lambda s: None)
    return pag, pdi


# ------------------------------------------------------------------ engines
@pytest.mark.skipif(not compat.IS_WINDOWS, reason="Windows only")
def test_windows_keeps_every_engine():
    assert ic.UNAVAILABLE == {}
    assert ic.available("pydirectinput") and ic.resolve_engine("pydirectinput") == "pydirectinput"
    assert compat.MOD == "ctrl" and compat.MOD_LABEL == "Ctrl"
    for type_id in ("type_text", "hotkey", "mouse", "find_widget"):
        field = next(f for f in get_action(type_id).fields if f.key == "engine")
        assert field.disabled_options == {}, type_id


@pytest.mark.skipif(not compat.IS_MAC, reason="macOS only")
def test_mac_disables_pydirectinput():
    assert "pydirectinput" in ic.UNAVAILABLE and compat.MOD == "command"
    for type_id in ("type_text", "hotkey", "mouse", "find_widget"):
        field = next(f for f in get_action(type_id).fields if f.key == "engine")
        assert "pydirectinput" in field.disabled_options, type_id
        # still listed, so workflows made on Windows show what they use
        assert "pydirectinput" in [v for v, _ in field.options]


def test_unavailable_engine_falls_back_to_pyautogui(as_mac, fakes):
    pag, pdi = fakes
    assert ic.resolve_engine("pydirectinput") == "pyautogui"
    ic.press("enter", engine="pydirectinput")
    ic.hotkey(["shift", "tab"], "pydirectinput")
    ic.click(10, 20, engine="pydirectinput", move_duration=0)
    ic.type_text("hi", engine="pydirectinput", interval=0)
    assert pdi.calls == []
    names = [c[0] for c in pag.calls]
    assert {"press", "hotkey", "moveTo", "click", "write"} <= set(names)


def test_type_text_step_from_windows_runs_on_mac(as_mac, fakes):
    pag, pdi = fakes
    wf, ids = build(("start", {}), ("type_text", {"text": "hello", "engine": "pydirectinput", "interval": 0}),
                    ("end", {}))
    chain(wf, ids)
    s = WorkflowEngine(wf, {"step_delay": 0}).run()
    assert s.status == COMPLETED, s.logs
    assert "".join(c[1] for c in pag.calls if c[0] == "write") == "hello" and pdi.calls == []
    assert any("Windows" in str(e) for e in s.logs)          # the user is told why


def test_engine_combo_shows_disabled_option(qapp):
    from PyQt5.QtWidgets import QComboBox
    from autopilot.ui.widgets import fill_combo
    c = QComboBox()
    fill_combo(c, ic.ENGINES, MAC_UNAVAILABLE, "pyautogui")
    item = c.model().item(c.findData("pydirectinput"))
    assert not item.isEnabled() and compat.WINDOWS_ONLY in item.text() and item.toolTip()
    assert c.currentData() == "pyautogui"
    # without disabled options it is exactly the old combo
    c2 = QComboBox()
    fill_combo(c2, ic.ENGINES, {}, "pydirectinput")
    assert [c2.itemText(i) for i in range(c2.count())] == [t for _, t in ic.ENGINES]
    assert all(c2.model().item(i).isEnabled() for i in range(c2.count()))
    assert c2.currentData() == "pydirectinput"


def test_inspector_shows_windows_step_with_disabled_engine(qapp):
    from autopilot.core.action import Field
    from autopilot.ui.inspector import FieldRow, Inspector
    f = Field("engine", "Engine", "choice", "pyautogui", options=ic.ENGINES, disabled_options=MAC_UNAVAILABLE)
    row = FieldRow(f, "pydirectinput", {"engine": "pydirectinput"}, Inspector())
    combo = row.editor
    # the step's saved engine stays visible (not silently rewritten), greyed out, with the reason
    assert combo.currentData() == "pydirectinput"
    assert not combo.model().item(combo.currentIndex()).isEnabled()
    assert "PyAutoGUI" in combo.toolTip()


# ---------------------------------------------------------------- startup
def test_mac_login_item(monkeypatch, tmp_path):
    agent = tmp_path / "LaunchAgents" / "com.autopilotpro.startup.plist"
    monkeypatch.setattr(startup, "mac_agent_path", lambda: agent)
    monkeypatch.setattr(sys, "platform", "darwin")
    is_registered, set_registered = startup.real_functions
    assert not is_registered()
    set_registered(True)
    plist = plistlib.loads(agent.read_bytes())
    assert is_registered() and plist["RunAtLoad"] is True
    assert plist["ProgramArguments"][-1] == "--startup"
    set_registered(False)
    set_registered(False)
    assert not is_registered() and not agent.exists()


def test_launcher_argv_for_mac_app(monkeypatch, tmp_path):
    exe = tmp_path / "AutoPilot Pro.app" / "Contents" / "MacOS" / "AutoPilotPro"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(sys, "executable", str(exe))
    argv = paths.launcher_argv(["--startup"])
    assert argv[:3] == ["/usr/bin/open", "-a", str(exe.parent.parent.parent.resolve())]
    assert argv[-2:] == ["--args", "--startup"]


# ---------------------------------------------------------------- browser
def test_mac_browser_discovery(monkeypatch, tmp_path):
    apps = tmp_path / "Applications"
    binary = apps / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    support = tmp_path / "Support"
    udd = support / "Google" / "Chrome"
    udd.mkdir(parents=True)
    (udd / "Local State").write_text('{"profile": {"info_cache": {"Default": {"name": "Me"}}}}', encoding="utf-8")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(browser, "_mac_app_dirs", lambda: [apps])
    monkeypatch.setattr(browser, "_mac_support_dir", lambda: support)
    assert browser.find_executable("chrome") == str(binary)
    assert browser.find_executable("brave") is None
    # a chosen .app bundle resolves to the binary inside it
    assert browser.find_executable("edge", str(apps / "Google Chrome.app")) == str(binary)
    assert browser.list_profiles("chrome") == [("Default", "Me")]


# ----------------------------------------------------------------- vision
def test_retina_capture_is_scaled_to_points():
    retina = Image.new("RGB", (2880, 1800))
    assert vision._to_points(retina, (1440, 900)).size == (1440, 900)
    same = Image.new("RGB", (1440, 900))
    assert vision._to_points(same, (1440, 900)) is same


# ------------------------------------------------------------ run program
@pytest.mark.skipif(not compat.IS_WINDOWS, reason="Windows only")
def test_run_program_summary_unchanged_on_windows():
    cls = get_action("run_program")
    assert cls.summary({"program": r"C:\Tools\app.exe"}) == "app.exe"
    assert cls.summary({"program": ""}) == "No program"
