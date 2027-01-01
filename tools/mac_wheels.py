"""macOS CI helper: keep the app runnable on older macOS than the build machine.

pip always picks the newest wheel the *build* Mac can run. On a macOS 15 runner that can be a
wheel built for macOS 14 or 15 (opencv-python 5.1 and numpy 2.x do this), so the packaged app
crashes on an older Mac - in a frozen app cv2 then fails with
"recursion is detected during loading of cv2 binary extensions".

    python tools/mac_wheels.py fix   11.0   # reinstall any wheel that needs a newer macOS
    python tools/mac_wheels.py check 11.0 "dist/AutoPilot Pro.app"   # fail if a binary needs a newer macOS

The target comes from MACOSX_DEPLOYMENT_TARGET in CI and is also written to the app's
LSMinimumSystemVersion (AutoPilotPro.spec), so what the app claims and what it ships agree.
"""
from __future__ import annotations

import platform
import re
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path

MAC_TAG = re.compile(r"macosx_(\d+)_(\d+)_(\w+)$")


def as_tuple(v: str):
    parts = [int(p) for p in v.split(".")][:2]
    return tuple(parts + [0] * (2 - len(parts)))


def arch() -> str:
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"


def wheel_min_macos(dist):
    """The lowest macOS the installed wheel says it needs, or None for pure-Python / non-mac tags."""
    text = dist.read_text("WHEEL") or ""
    best = None
    for line in text.splitlines():
        if not line.startswith("Tag:"):
            continue
        plat = line.split("-")[-1].strip()
        m = MAC_TAG.match(plat)
        if m:
            v = (int(m.group(1)), int(m.group(2)))
            best = v if best is None else min(best, v)
    return best


def fix(target: str) -> int:
    want = as_tuple(target)
    plat = f"macosx_{want[0]}_{want[1]}_{arch()}"
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    stale = {}
    for dist in metadata.distributions():
        need = wheel_min_macos(dist)
        if need and need > want:
            stale[dist.metadata["Name"]] = dist.version
            print(f"{dist.metadata['Name']} {dist.version} needs macOS {need[0]}.{need[1]} > {target}")
    if not stale:
        print(f"all installed wheels run on macOS {target}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, ver in stale.items():
            # --platform makes pip accept this macOS version *or older*, so it picks a compatible build.
            subprocess.run([sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
                            "--platform", plat, "--python-version", py, "--implementation", "cp",
                            "-d", tmp, f"{name}=={ver}"], check=True)
        wheels = sorted(str(p) for p in Path(tmp).glob("*.whl"))
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--force-reinstall", *wheels],
                       check=True)
    return 0


def macho_min_macos(path: Path):
    """Minimum macOS of a Mach-O file (per architecture slice, highest wins), or None if not Mach-O."""
    with open(path, "rb") as fh:
        magic = fh.read(4)
    if magic not in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
        return None
    out = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True).stdout
    found = []
    lines = out.splitlines()
    for i, line in enumerate(lines):
        line = line.strip()
        if line == "cmd LC_BUILD_VERSION":
            for nxt in lines[i + 1:i + 6]:
                if nxt.strip().startswith("minos "):
                    found.append(as_tuple(nxt.split()[1]))
        elif line == "cmd LC_VERSION_MIN_MACOSX":
            for nxt in lines[i + 1:i + 4]:
                if nxt.strip().startswith("version "):
                    found.append(as_tuple(nxt.split()[1]))
    return max(found) if found else None


def check(target: str, app: str) -> int:
    want = as_tuple(target)
    bad = []
    for f in Path(app).rglob("*"):
        if f.is_file() and not f.is_symlink():
            need = macho_min_macos(f)
            if need and need > want:
                bad.append(f"{f.relative_to(app)}  needs macOS {need[0]}.{need[1]}")
    if bad:
        print(f"These binaries do not run on macOS {target}:")
        print("\n".join("  " + b for b in sorted(bad)))
        return 1
    print(f"every binary in {app} runs on macOS {target}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "fix":
        sys.exit(fix(sys.argv[2]))
    if len(sys.argv) >= 4 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2], sys.argv[3]))
    sys.exit(__doc__)
