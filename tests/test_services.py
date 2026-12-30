"""Services and device-facing actions, with every real side effect replaced by a fake.

Nothing here moves the mouse, presses keys, opens a browser or posts to Discord.
The one test that reads the real screen is marked ``screen`` (skipped on CI).
"""
import json
import os
import sys
import types

import numpy as np
import pytest
from PIL import Image

from conftest import build, chain, run

from autopilot import compat, paths
from autopilot.core.engine import COMPLETED, FAILED
from autopilot.services import browser, discord, input_control as ic, startup, storage, vision

windows_only = pytest.mark.skipif(not compat.IS_WINDOWS, reason="Windows-only behaviour")


# ------------------------------------------------------------------- helpers
def noise_image(w=400, h=300, seed=1):
    rng = np.random.default_rng(seed)
    return Image.fromarray(rng.integers(0, 255, (h, w, 3), dtype=np.uint8), "RGB")


@pytest.fixture
def template(tmp_path):
    """A screen image plus a patch cut out at a known position."""
    screen = noise_image()
    patch = screen.crop((120, 80, 180, 120))
    path = tmp_path / "patch.png"
    patch.save(path)
    return screen, str(path)


class FakeInput:
    """Stands in for pyautogui and pydirectinput."""
    KEYBOARD_MAPPING = {c: 1 for c in "abcdefghijklmnopqrstuvwxyz0123456789-=[]\\;',./` "}

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def rec(*a, **k):
            self.calls.append((name,) + a)
            return (0, 0) if name == "position" else None
        return rec


@pytest.fixture
def fake_input(monkeypatch):
    fake = FakeInput()
    monkeypatch.setattr(ic, "_pag", lambda: fake)
    monkeypatch.setattr(ic, "_pdi", lambda: fake)
    monkeypatch.setattr(ic, "set_clipboard_text", lambda t: fake.calls.append(("clipboard", t)))
    monkeypatch.setattr(ic.time, "sleep", lambda s: None)
    return fake


class FakeResponse:
    def __init__(self, code=204, text=""):
        self.status_code, self.text = code, text


@pytest.fixture
def fake_post(monkeypatch):
    sent = []

    def post(url, **kw):
        sent.append((url, kw))
        return FakeResponse(sent and getattr(post, "code", 204))
    monkeypatch.setattr(discord.requests, "post", post)
    post.sent = sent
    return post


# -------------------------------------------------------------------- vision
def test_best_match_finds_patch(template):
    screen, path = template
    m = vision.best_match(path, screen=(screen, (1000, 50)))
    assert m.score > 0.99
    assert (m.x, m.y, m.w, m.h) == (1120, 130, 60, 40)
    assert m.center == (1150, 150)


def test_best_match_colour_and_multiscale(template):
    screen, path = template
    m = vision.best_match(path, grayscale=False, multiscale=True, screen=(screen, (0, 0)))
    assert m.score > 0.99 and (m.x, m.y) == (120, 80)


def test_best_match_template_bigger_than_screen(tmp_path):
    big = tmp_path / "big.png"
    noise_image(500, 500).save(big)
    assert vision.best_match(str(big), screen=(noise_image(100, 100), (0, 0))) is None


def test_locate_threshold(monkeypatch, template):
    screen, path = template
    monkeypatch.setattr(vision, "grab", lambda region=None: (screen, (0, 0)))
    assert vision.locate(path, 0.9) is not None
    other = noise_image(seed=7)
    monkeypatch.setattr(vision, "grab", lambda region=None: (other, (0, 0)))
    assert vision.locate(path, 0.9) is None


def test_difference_percent():
    a = Image.new("RGB", (100, 100), "white")
    b = a.copy()
    assert vision.difference_percent(a, b) == 0.0
    b.paste((0, 0, 0), (0, 0, 50, 100))
    assert vision.difference_percent(a, b) == pytest.approx(50.0)
    assert vision.difference_percent(a, b.resize((50, 50))) == pytest.approx(50.0, abs=2)


def test_save_image_prunes_and_names(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "CAPTURES_DIR", tmp_path)
    p = vision.save_image(noise_image(20, 20), "unit")
    assert os.path.exists(p) and os.path.basename(p).startswith("unit")


@pytest.mark.screen
def test_locate_on_real_screen(tmp_path):
    """Reads (never changes) the real desktop: a patch of it must be found where it was cut."""
    vision.ensure_dpi_awareness()
    img, (ox, oy) = vision.grab()
    w, h = img.size
    best, box = -1, None
    for y in range(0, h - 60, 90):
        for x in range(0, w - 120, 150):
            v = np.asarray(img.crop((x, y, x + 120, y + 60)).convert("L")).std()
            if v > best:
                best, box = v, (x, y, x + 120, y + 60)
    if best < 20:
        pytest.skip("screen has no detailed area to match")
    p = tmp_path / "patch.png"
    img.crop(box).save(p)
    m = vision.best_match(str(p), screen=(img, (ox, oy)))
    assert m.score > 0.9
    # The screen may show the same thing twice (repeated text lines): any visually identical copy is a hit.
    found = img.crop((m.x - ox, m.y - oy, m.x - ox + m.w, m.y - oy + m.h))
    diff = np.abs(np.asarray(found, dtype=int) - np.asarray(img.crop(box), dtype=int))
    assert diff.max() <= 8, "matched an area that looks different from the patch"


# --------------------------------------------------------------------- input
@pytest.mark.parametrize("combo,keys", [
    ("Ctrl+Shift+Esc", ["ctrl", "shift", "esc"]),
    ("control + return", ["ctrl", "enter"]),
    ("Win+D", ["command" if compat.IS_MAC else "win", "d"]),
    ("ctrl++", ["ctrl"]),
    ("", []),
])
def test_parse_keys(combo, keys):
    assert ic.parse_keys(combo) == keys


@windows_only
def test_pydirectinput_typing_handles_shift_and_unicode(fake_input):
    ic.type_text("aB!\né", engine="pydirectinput", interval=0)
    calls = fake_input.calls
    assert ("press", "a") in calls
    i = calls.index(("press", "b"))
    assert calls[i - 1] == ("keyDown", "shift") and calls[i + 1] == ("keyUp", "shift")
    assert ("press", "1") in calls                 # "!" is shift+1
    assert ("press", "enter") in calls
    assert ("clipboard", "é") in calls             # not a scan code -> paste


def test_pyautogui_typing_is_chunked_and_checks_stop(fake_input):
    checks = []
    ic.type_text("x" * 45, engine="pyautogui", interval=0, check=lambda: checks.append(1))
    writes = [c for c in fake_input.calls if c[0] == "write"]
    assert "".join(c[1] for c in writes) == "x" * 45 and len(checks) == 3


def test_clipboard_typing(fake_input):
    ic.type_text("héllo", engine="clipboard")
    assert ("clipboard", "héllo") in fake_input.calls
    assert ("hotkey", compat.MOD, "v") in fake_input.calls


@windows_only
def test_hotkey_engines(fake_input):
    ic.hotkey(["ctrl", "c"], "pydirectinput")
    assert [c[0] for c in fake_input.calls] == ["keyDown", "keyDown", "keyUp", "keyUp"]
    fake_input.calls.clear()
    ic.hotkey(["alt", "tab"])
    assert fake_input.calls[0][:3] == ("hotkey", "alt", "tab")


def test_type_text_action(fake_input):
    wf, ids = build(("start", {}), ("type_text", {"text": "hi {who}", "engine": "pyautogui", "interval": 0,
                                                   "press_enter": True}), ("end", {}))
    chain(wf, ids)
    wf.nodes[ids[0]].params = {}
    from autopilot.core.engine import WorkflowEngine
    eng = WorkflowEngine(wf, {"step_delay": 0})
    eng.ctx.vars["who"] = "there"
    s = eng.run()
    assert s.status == COMPLETED
    typed = "".join(c[1] for c in fake_input.calls if c[0] == "write")
    assert typed == "hi there"


def test_find_widget_click(fake_input, monkeypatch, template):
    screen, path = template
    monkeypatch.setattr(vision, "grab", lambda region=None: (screen, (0, 0)))
    name = storage.import_asset_file(path)
    wf, ids = build(("start", {}), ("find_widget", {"image": name, "mode": "click", "timeout": 0,
                                                     "offset_x": 5, "move_duration": 0}), ("end", {}))
    chain(wf, ids)
    s, rec = run(wf)
    assert s.status == COMPLETED, rec.logs
    names = [c[0] for c in fake_input.calls]
    assert names.index("moveTo") < names.index("click")
    assert [c for c in fake_input.calls if c[0] == "moveTo"][0][1:3] == (155, 100)   # centre + offset_x


def test_find_widget_not_found_takes_failure_branch(fake_input, monkeypatch, template):
    _, path = template
    other = noise_image(seed=9)
    monkeypatch.setattr(vision, "grab", lambda region=None: (other, (0, 0)))
    name = storage.import_asset_file(path)
    wf, ids = build(("start", {}), ("find_widget", {"image": name, "timeout": 0}),
                    ("set_var", {"name": "fallback", "value": "1"}))
    wf.connect(ids[0], "next", ids[1])
    wf.connect(ids[1], "failure", ids[2])
    s, rec = run(wf)
    assert s.status == COMPLETED and not [c for c in fake_input.calls if c[0] == "click"]
    assert any("not found" in m for m in rec.messages())


def test_find_widget_missing_image_fails(fake_input):
    wf, ids = build(("start", {}), ("find_widget", {"image": "", "timeout": 0}), ("end", {}))
    chain(wf, ids)
    assert run(wf)[0].status == FAILED


def test_monitor_detects_change(monkeypatch):
    frames = iter([Image.new("RGB", (50, 50), "white")] * 2 + [Image.new("RGB", (50, 50), "black")] * 5)
    monkeypatch.setattr(vision, "grab", lambda region=None: (next(frames), (0, 0)))
    wf, ids = build(("start", {}), ("monitor", {"mode": "region_change", "interval": 0.2,
                                                 "region": [0, 0, 50, 50]}), ("end", {}))
    wf.connect(ids[0], "next", ids[1])
    wf.connect(ids[1], "changed", ids[2])
    s, rec = run(wf)
    assert s.status == COMPLETED, rec.logs
    assert any("Change detected" in m for m in rec.messages())


# ------------------------------------------------------------------- discord
def test_is_webhook():
    assert discord.is_webhook("https://discord.com/api/webhooks/1/abc")
    assert not discord.is_webhook("https://example.com/hook")


def test_discord_text_and_image(fake_post, tmp_path):
    discord.send("https://discord.com/api/webhooks/1/x", "hello", username="Bot")
    url, kw = fake_post.sent[-1]
    assert kw["json"] == {"content": "hello", "username": "Bot"}
    img = tmp_path / "a.png"
    noise_image(10, 10).save(img)
    discord.send("https://discord.com/api/webhooks/1/x", "x" * 3000, image_path=str(img))
    _, kw = fake_post.sent[-1]
    assert "file" in kw["files"] and len(json.loads(kw["data"]["payload_json"])["content"]) == 2000


def test_discord_errors(fake_post):
    with pytest.raises(ValueError):
        discord.send("", "hi")
    with pytest.raises(ValueError):
        discord.send("https://discord.com/api/webhooks/1/x", "  ")
    fake_post.code = 400
    with pytest.raises(RuntimeError):
        discord.send("https://discord.com/api/webhooks/1/x", "hi")


def test_discord_action_uses_default_webhook(fake_post):
    wf, ids = build(("start", {}), ("discord", {"send": "text", "message": "Run {workflow}"}), ("end", {}))
    chain(wf, ids)
    s, rec = run(wf, settings={"discord_webhook": "https://discord.com/api/webhooks/9/z"})
    assert s.status == COMPLETED, rec.logs
    url, kw = fake_post.sent[-1]
    assert url.endswith("/9/z") and kw["json"]["content"] == "Run test"


def test_discord_action_without_webhook_fails(fake_post):
    wf, ids = build(("start", {}), ("discord", {"send": "text", "message": "x"}), ("end", {}))
    chain(wf, ids)
    assert run(wf)[0].status == FAILED and not fake_post.sent


# ------------------------------------------------------------------- browser
@windows_only
def test_list_profiles(monkeypatch, tmp_path):
    udd = tmp_path / "Google" / "Chrome" / "User Data"
    udd.mkdir(parents=True)
    (udd / "Local State").write_text(json.dumps({"profile": {"info_cache": {
        "Profile 2": {"name": "Work", "user_name": "w@example.com"},
        "Default": {"name": "Personal"}}}}), encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert browser.list_profiles("chrome") == [("Default", "Personal"), ("Profile 2", "Work  (w@example.com)")]
    assert browser.list_profiles("edge") == []


@pytest.fixture
def fake_popen(monkeypatch, tmp_path):
    exe = tmp_path / "chrome.exe"
    exe.write_text("")

    class Launched(list):
        pass
    launched = Launched()
    monkeypatch.setattr(browser.subprocess, "Popen", lambda args, **kw: launched.append(args))
    launched.exe = str(exe)
    return launched


def test_open_url_arguments(fake_popen):
    browser.open_url("zoom.us/j/1", "chrome", profile="Profile 2", mode="new_window",
                     maximized=True, executable=fake_popen.exe)
    args = fake_popen[-1]
    assert args[0] == fake_popen.exe
    assert "--profile-directory=Profile 2" in args and "--new-window" in args and "--start-maximized" in args
    assert args[-1] == "https://zoom.us/j/1"
    browser.open_url("https://a.b", "edge", mode="incognito", executable=fake_popen.exe)
    assert "--inprivate" in fake_popen[-1]
    browser.open_url("https://a.b", "chrome", mode="app", executable=fake_popen.exe)
    assert fake_popen[-1][-1] == "--app=https://a.b"


def test_open_url_errors(monkeypatch):
    with pytest.raises(ValueError):
        browser.open_url("")
    monkeypatch.setattr(browser, "find_executable", lambda b, o="": None)
    with pytest.raises(FileNotFoundError):
        browser.open_url("https://a.b", "brave")


def test_open_url_action(fake_popen, monkeypatch):
    monkeypatch.setattr(browser, "find_executable", lambda b, o="": fake_popen.exe)
    wf, ids = build(("start", {}), ("open_url", {"url": "https://example.com/{who}", "browser": "chrome"}),
                    ("end", {}))
    chain(wf, ids)
    from autopilot.core.engine import WorkflowEngine
    eng = WorkflowEngine(wf, {"step_delay": 0})
    eng.ctx.vars["who"] = "me"
    monkeypatch.setattr("time.sleep", lambda s: None)
    s = eng.run()
    assert s.status == COMPLETED, s.logs
    assert any(a.endswith("https://example.com/me") for a in fake_popen[-1])


# ------------------------------------------------------------------- startup
def test_startup_registry_with_fake_winreg(monkeypatch):
    store = {}

    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def query(k, name):
        if name not in store:
            raise OSError
        return store[name], 1

    def delete(k, name):
        if name not in store:
            raise OSError
        del store[name]

    fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1,
                                 OpenKey=lambda *a: Key(), QueryValueEx=query,
                                 SetValueEx=lambda k, n, r, t, v: store.__setitem__(n, v),
                                 DeleteValue=delete)
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(sys, "platform", "win32")
    is_registered, set_registered = startup.real_functions
    assert not is_registered()
    set_registered(True)
    assert is_registered() and store["AutoPilotPro"].endswith("--startup")
    set_registered(False)
    set_registered(False)
    assert not is_registered()


def test_launcher_command(monkeypatch):
    cmd = paths.launcher_command(["--startup"])
    assert cmd.endswith("--startup") and "main.py" in cmd
    monkeypatch.setattr(paths, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\AutoPilotPro\AutoPilotPro.exe")
    assert paths.launcher_command(["--startup"]) == r'"C:\Apps\AutoPilotPro\AutoPilotPro.exe" --startup'
