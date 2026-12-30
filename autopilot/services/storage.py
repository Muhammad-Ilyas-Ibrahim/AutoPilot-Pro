"""Workflow repository, image assets, settings and run history persistence."""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .. import paths
from ..core.workflow import Workflow

EXPORT_FORMAT = "autopilot-workflow"
EXPORT_EXT = ".apflow"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# =============================================================== assets

def asset_path(name: str) -> Optional[Path]:
    """Resolve an image reference (asset file name or absolute path)."""
    if not name:
        return None
    p = Path(name)
    if p.is_absolute():
        return p
    return paths.ASSETS_DIR / name


def import_asset_file(src: str) -> str:
    paths.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(src).suffix.lower() or ".png"
    name = f"img_{uuid.uuid4().hex[:12]}{ext}"
    shutil.copy2(src, paths.ASSETS_DIR / name)
    return name


def import_asset_bytes(data: bytes, ext: str = ".png") -> str:
    paths.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    name = f"img_{uuid.uuid4().hex[:12]}{ext}"
    (paths.ASSETS_DIR / name).write_bytes(data)
    return name


def new_asset_name(ext: str = ".png") -> str:
    paths.ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    return f"img_{uuid.uuid4().hex[:12]}{ext}"


def _walk_images(obj) -> Iterable[str]:
    if isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_images(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_images(v)
    elif isinstance(obj, str) and obj.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
        yield obj


def workflow_assets(wf: Workflow) -> List[str]:
    names = []
    for n in wf.nodes.values():
        for ref in _walk_images(n.params):
            p = asset_path(ref)
            if p and p.exists() and ref not in names:
                names.append(ref)
    return names


# =========================================================== repository

class WorkflowRepository:
    def __init__(self, folder: Path = None):
        self.folder = Path(folder or paths.WORKFLOWS_DIR)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._cache: Dict[str, Workflow] = {}
        self._lock = threading.RLock()
        self.reload()

    def reload(self) -> None:
        with self._lock:
            self._cache.clear()
            for f in sorted(self.folder.glob("*.json")):
                try:
                    wf = Workflow.from_dict(json.loads(f.read_text(encoding="utf-8")))
                    self._cache[wf.id] = wf
                except Exception:
                    continue

    def list(self) -> List[Workflow]:
        with self._lock:
            return sorted(self._cache.values(), key=lambda w: (w.group.lower(), w.name.lower()))

    def get(self, ref: str) -> Optional[Workflow]:
        """Look up by id, or by (case-insensitive) name."""
        with self._lock:
            if ref in self._cache:
                return self._cache[ref].clone()
            for wf in self._cache.values():
                if wf.name.lower() == (ref or "").lower():
                    return wf.clone()
        return None

    def exists(self, wf_id: str) -> bool:
        return wf_id in self._cache

    def save(self, wf: Workflow) -> None:
        with self._lock:
            wf.modified = time.time()
            _atomic_write(self.folder / f"{wf.id}.json", json.dumps(wf.to_dict(), indent=2))
            self._cache[wf.id] = wf.clone()

    def delete(self, wf_id: str) -> None:
        with self._lock:
            self._cache.pop(wf_id, None)
            (self.folder / f"{wf_id}.json").unlink(missing_ok=True)

    def unique_name(self, base: str) -> str:
        names = {w.name.lower() for w in self._cache.values()}
        if base.lower() not in names:
            return base
        i = 2
        while f"{base} ({i})".lower() in names:
            i += 1
        return f"{base} ({i})"

    def duplicate(self, wf_id: str) -> Optional[Workflow]:
        src = self.get(wf_id)
        if not src:
            return None
        wf = src.clone(new_identity=True)
        wf.name = self.unique_name(f"{src.name} copy")
        self.save(wf)
        return wf

    # ----------------------------------------------------- import / export
    def export(self, wf: Workflow, dest: str) -> None:
        assets = {}
        for ref in workflow_assets(wf):
            p = asset_path(ref)
            assets[Path(ref).name] = base64.b64encode(p.read_bytes()).decode("ascii")
        data = wf.to_dict()
        # Absolute image paths become plain asset names inside the bundle.
        data = json.loads(json.dumps(data))
        self._rewrite_refs(data, {ref: Path(ref).name for ref in workflow_assets(wf)})
        bundle = {"format": EXPORT_FORMAT, "version": 1, "exported": time.time(),
                  "workflow": data, "assets": assets}
        _atomic_write(Path(dest), json.dumps(bundle, indent=2))

    def import_file(self, src: str) -> Workflow:
        raw = json.loads(Path(src).read_text(encoding="utf-8"))
        if raw.get("format") == EXPORT_FORMAT:
            data, assets = raw["workflow"], raw.get("assets", {})
        else:  # a bare workflow json
            data, assets = raw, {}
        mapping = {}
        for name, b64 in assets.items():
            new = import_asset_bytes(base64.b64decode(b64), Path(name).suffix or ".png")
            mapping[name] = new
        self._rewrite_refs(data, mapping)
        wf = Workflow.from_dict(data)
        if self.exists(wf.id):
            wf = wf.clone(new_identity=True)
        wf.name = self.unique_name(wf.name)
        self.save(wf)
        return wf

    @staticmethod
    def _rewrite_refs(obj, mapping: Dict[str, str]) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v in mapping:
                    obj[k] = mapping[v]
                else:
                    WorkflowRepository._rewrite_refs(v, mapping)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                if isinstance(v, str) and v in mapping:
                    obj[i] = mapping[v]
                else:
                    WorkflowRepository._rewrite_refs(v, mapping)


# ============================================================= settings

DEFAULT_SETTINGS = {
    "theme": "Blue Aura",
    "mode": "light",
    "discord_webhook": "",
    "discord_username": "AutoPilot Pro",
    "default_type_engine": "pyautogui",
    "default_mouse_engine": "pyautogui",
    "failsafe": True,
    "step_delay": 0.02,
    "verbose_errors": False,
    "minimize_during_run": False,
    "close_to_tray": True,
    "launch_at_login": False,
    "autosave": True,
    "chrome_path": "",
    "edge_path": "",
    "brave_path": "",
    "groups": [],
    "history_limit": 300,
    "custom_titlebar": True,
    "show_grid": True,
    "snap_to_grid": True,
    "open_tabs": [],
    "first_run_done": False,
}


class Settings(dict):
    def __init__(self, path: Path = None):
        super().__init__(DEFAULT_SETTINGS)
        self.path = Path(path or paths.SETTINGS_FILE)
        self.load()

    def load(self) -> None:
        try:
            self.update(json.loads(self.path.read_text(encoding="utf-8")))
        except Exception:
            pass

    def save(self) -> None:
        try:
            _atomic_write(self.path, json.dumps(dict(self), indent=2))
        except Exception:
            pass


# ============================================================== history

class RunHistory:
    def __init__(self, folder: Path = None, limit: int = 300):
        self.file = Path(folder or paths.HISTORY_DIR) / "runs.jsonl"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.limit = limit
        self._lock = threading.Lock()

    def append(self, summary: Dict) -> None:
        rec = dict(summary)
        logs = rec.get("logs", [])
        if len(logs) > 500:
            rec["logs"] = logs[:50] + [{"t": logs[50]["t"], "level": "debug",
                                         "msg": f"… {len(logs) - 500} entries trimmed …", "node": None}] + logs[-450:]
        with self._lock:
            with open(self.file, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            self._trim()

    def _trim(self) -> None:
        try:
            lines = self.file.read_text(encoding="utf-8").splitlines()
            if len(lines) > self.limit * 1.2:
                _atomic_write(self.file, "\n".join(lines[-self.limit:]) + "\n")
        except Exception:
            pass

    def list(self, workflow_id: Optional[str] = None, limit: int = 500) -> List[Dict]:
        out = []
        try:
            with self._lock:
                lines = self.file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return out
        for line in reversed(lines):
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if workflow_id and rec.get("workflow_id") != workflow_id:
                continue
            out.append(rec)
            if len(out) >= limit:
                break
        return out

    def clear(self) -> None:
        with self._lock:
            self.file.unlink(missing_ok=True)
