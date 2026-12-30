"""Persistence (workflows, bundles, settings, history) and the schedule rules."""
import datetime as dt
import json

import pytest

from autopilot import samples
from autopilot.core.workflow import new_workflow
from autopilot.services import scheduler as S
from autopilot.services import storage

MONDAY = dt.datetime(2026, 12, 28, 11, 0)       # a Monday


# ------------------------------------------------------------------ workflows
def test_save_get_delete(repo):
    wf = new_workflow("Alpha")
    repo.save(wf)
    assert repo.exists(wf.id)
    assert repo.get(wf.id).name == "Alpha"
    assert repo.get("alpha").id == wf.id               # by name, case-insensitive
    repo.reload()
    assert [w.name for w in repo.list()] == ["Alpha"]
    repo.delete(wf.id)
    assert repo.get(wf.id) is None


def test_unique_name_and_duplicate(repo):
    wf = new_workflow("Beta")
    repo.save(wf)
    assert repo.unique_name("Beta") != "Beta"
    dup = repo.duplicate(wf.id)
    assert dup.id != wf.id and dup.name != wf.name and repo.exists(dup.id)


def test_export_import_bundle_with_assets(repo, tmp_path):
    wf = samples.zoom_joiner()
    repo.save(wf)
    out = tmp_path / "zoom.apflow"
    repo.export(wf, str(out))
    bundle = json.loads(out.read_text(encoding="utf-8"))
    # Some sample images are private and git-ignored, so count whichever are present.
    present = len(list((storage.paths.SAMPLES_DIR / "images").glob("*.png")))
    assert len(bundle["assets"]) == present >= 1
    wf2 = repo.import_file(str(out))
    assert wf2.id != wf.id
    imgs = storage.workflow_assets(wf2)
    assert len(imgs) == present and all(storage.asset_path(i).exists() for i in imgs)


def test_import_rejects_garbage(repo, tmp_path):
    bad = tmp_path / "bad.apflow"
    bad.write_text("not json", encoding="utf-8")
    with pytest.raises(Exception):
        repo.import_file(str(bad))


def test_imported_assets_get_fresh_names(repo, tmp_path):
    """Asset names inside a bundle are never used as file paths on disk."""
    import base64
    wf = new_workflow("Evil")
    wf.nodes[wf.start_node().id].params["image"] = "..\\..\\evil.png"
    bundle = {"format": storage.EXPORT_FORMAT, "version": 1, "workflow": wf.to_dict(),
              "assets": {"..\\..\\evil.png": base64.b64encode(b"png").decode()}}
    src = tmp_path / "evil.apflow"
    src.write_text(json.dumps(bundle), encoding="utf-8")
    wf2 = repo.import_file(str(src))
    ref = wf2.nodes[wf2.start_node().id].params["image"]
    assert ref.startswith("img_") and ".." not in ref
    assert storage.asset_path(ref).parent == storage.paths.ASSETS_DIR
    assert storage.asset_path("") is None


def test_import_asset_bytes():
    name = storage.import_asset_bytes(b"\x89PNG fake", ".png")
    assert storage.asset_path(name).read_bytes() == b"\x89PNG fake"


# ------------------------------------------------------------------- settings
def test_settings_defaults_and_persistence(tmp_path):
    f = tmp_path / "settings.json"
    s = storage.Settings(f)
    assert s["theme"] == storage.DEFAULT_SETTINGS["theme"]
    s["mode"] = "dark"
    s.save()
    assert storage.Settings(f)["mode"] == "dark"
    f.write_text("{broken", encoding="utf-8")
    assert storage.Settings(f)["mode"] == storage.DEFAULT_SETTINGS["mode"]


# -------------------------------------------------------------------- history
def test_history_append_filter_trim(tmp_path):
    h = storage.RunHistory(tmp_path, limit=10)
    for i in range(30):
        h.append({"run_id": str(i), "workflow_id": "a" if i % 2 else "b", "logs": []})
    rows = h.list()
    assert rows[0]["run_id"] == "29" and len(rows) <= 12
    assert all(r["workflow_id"] == "a" for r in h.list("a"))
    h.clear()
    assert h.list() == []


def test_history_trims_long_logs(tmp_path):
    h = storage.RunHistory(tmp_path)
    logs = [{"t": i, "level": "info", "msg": str(i), "node": None} for i in range(2000)]
    h.append({"run_id": "x", "logs": logs})
    assert len(h.list()[0]["logs"]) == 501


# ------------------------------------------------------------------ scheduler
def test_startup_window_and_days():
    s = S.Schedule(kind="startup", days=[0, 1, 2, 3, 4], window_enabled=True,
                   window_start="10:45", window_end="12:15")
    assert S.startup_allowed(s, MONDAY)
    assert not S.startup_allowed(s, MONDAY.replace(hour=12, minute=30))
    assert not S.startup_allowed(s, MONDAY - dt.timedelta(days=1))       # Sunday
    assert "weekdays" in S.describe(s)


def test_overnight_window():
    s = S.Schedule(kind="interval", days=list(range(7)), window_enabled=True,
                   window_start="22:00", window_end="02:00", interval_minutes=5)
    assert S.in_window(s, MONDAY.replace(hour=23))
    assert S.in_window(s, MONDAY.replace(hour=1))
    assert not S.in_window(s, MONDAY.replace(hour=12))


def test_weekly_fires_once():
    w = S.Schedule(kind="weekly", days=[0], time="09:00")
    assert S.is_due(w, MONDAY.replace(hour=9, minute=3))
    assert not S.is_due(w, MONDAY.replace(hour=8, minute=59))
    w.last_run = MONDAY.replace(hour=9, minute=0, second=30).timestamp()
    assert not S.is_due(w, MONDAY.replace(hour=9, minute=4))
    nxt = S.next_run(w, MONDAY)
    assert nxt.weekday() == 0 and nxt > MONDAY


def test_interval_and_once():
    i = S.Schedule(kind="interval", days=list(range(7)), interval_minutes=10)
    assert S.is_due(i, MONDAY)
    i.last_run = MONDAY.timestamp()
    assert not S.is_due(i, MONDAY + dt.timedelta(minutes=5))
    assert S.is_due(i, MONDAY + dt.timedelta(minutes=10, seconds=1))
    o = S.Schedule(kind="once", date="2026-12-28", time="10:58")
    assert S.is_due(o, MONDAY)
    assert not S.is_due(o, MONDAY + dt.timedelta(hours=2))     # missed by far: skipped
    o.last_run = MONDAY.timestamp()
    assert not S.is_due(o, MONDAY)                               # never twice
    assert S.next_run(S.Schedule(kind="once", date="2026-12-29", time="09:00"), MONDAY).day == 29


def test_disabled_schedule_never_due():
    s = S.Schedule(kind="interval", days=list(range(7)), interval_minutes=1, enabled=False)
    assert not S.is_due(s, MONDAY)


def test_schedule_store(tmp_path):
    store = S.ScheduleStore(tmp_path / "s.json")
    a = S.Schedule(workflow_id="wf1", kind="startup", days=[0])
    b = S.Schedule(workflow_id="wf2", kind="daily")
    store.upsert(a)
    store.upsert(b)
    store.save()
    again = S.ScheduleStore(tmp_path / "s.json")
    assert {s.id for s in again.items} == {a.id, b.id}
    assert again.has_startup()
    assert [s.id for s in again.for_workflow("wf2")] == [b.id]
    again.remove_workflow("wf1")
    assert not again.has_startup()
    again.delete(b.id)
    assert again.items == []


def test_samples_install_is_idempotent(repo, tmp_path):
    store = S.ScheduleStore(tmp_path / "s.json")
    settings = storage.Settings(tmp_path / "settings.json")
    samples.install(repo, store, settings)
    n_wf, n_s = len(repo.list()), len(store.items)
    assert n_wf >= 2 and n_s >= 1
    assert all(not s.enabled for s in store.items)       # nothing runs until the user enables it
    samples.install(repo, store, settings)
    assert (len(repo.list()), len(store.items)) == (n_wf, n_s)
