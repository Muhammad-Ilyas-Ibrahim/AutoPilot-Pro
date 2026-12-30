"""Build the Windows onedir package.

    python tools/build.py                 # version from autopilot/__init__.py
    python tools/build.py --version v1.2.0  # stamp a version first (what CI does with the git tag)

Steps: stamp version -> render app.ico from the in-app logo -> write the exe's
version resource -> PyInstaller (AutoPilotPro.spec) -> dist/AutoPilotPro-<ver>-win64.zip
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INIT = ROOT / "autopilot" / "__init__.py"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
VERSION_RE = re.compile(r'^__version__ = "([^"]*)"', re.M)


def normalise(tag: str) -> str:
    """'v1.2.3' / 'release-1.2.3' / '1.2.3-beta.1' -> '1.2.3' style text kept for display."""
    tag = tag.strip()
    m = re.search(r"(\d+(?:\.\d+){0,3}(?:[-+][0-9A-Za-z.\-]+)?)$", tag)
    if not m:
        raise SystemExit(f"Cannot read a version number from tag {tag!r} (expected e.g. v1.2.0)")
    return m.group(1)


def numeric(version: str):
    parts = [int(p) for p in re.findall(r"\d+", version.split("-")[0].split("+")[0])][:4]
    return tuple(parts + [0] * (4 - len(parts)))


def current_version() -> str:
    return VERSION_RE.search(INIT.read_text(encoding="utf-8")).group(1)


def stamp_version(version: str) -> None:
    text = INIT.read_text(encoding="utf-8")
    INIT.write_text(VERSION_RE.sub(f'__version__ = "{version}"', text), encoding="utf-8")
    print(f"version -> {version}")


def make_icon(dest: Path) -> None:
    """Render the in-app logo (SVG) to a multi-size .ico."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PIL import Image
    from PyQt5.QtCore import QBuffer, QIODevice
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841 (needed for QPixmap)
    from autopilot.ui import icons
    from autopilot.ui.theme import ACCENTS

    icons.DPR = 1.0
    images = []
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = icons.logo_pixmap(ACCENTS["Blue Aura"], size)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        from io import BytesIO
        images.append(Image.open(BytesIO(bytes(buf.data()))).convert("RGBA"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    images[-1].save(dest, format="ICO", sizes=[im.size for im in images], append_images=images[:-1])
    print(f"icon -> {dest}")


def write_version_resource(dest: Path, version: str) -> None:
    sys.path.insert(0, str(ROOT))
    from autopilot import APP_ID, APP_NAME
    n = numeric(version)
    dest.write_text(f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={n}, prodvers={n}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{APP_NAME}'),
      StringStruct('FileDescription', '{APP_NAME}'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', '{APP_ID}'),
      StringStruct('OriginalFilename', '{APP_ID}.exe'),
      StringStruct('ProductName', '{APP_NAME}'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")


def run_pyinstaller() -> Path:
    shutil.rmtree(DIST / "AutoPilotPro", ignore_errors=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"), str(ROOT / "AutoPilotPro.spec")]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)
    out = DIST / "AutoPilotPro"
    if not (out / "AutoPilotPro.exe").exists():
        raise SystemExit("PyInstaller finished but AutoPilotPro.exe is missing")
    leaked = [p for name in ("zoom_url.txt", "MeetingJoined_Sign_2.png") for p in out.rglob(name)]
    if leaked:
        raise SystemExit(f"Private file ended up in the bundle: {leaked}")
    return out


def make_zip(folder: Path, version: str) -> Path:
    archive = DIST / f"AutoPilotPro-{version}-win64.zip"
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, Path("AutoPilotPro") / f.relative_to(folder))
    print(f"zip -> {archive} ({archive.stat().st_size / 1e6:.1f} MB)")
    return archive


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="version or git tag to stamp, e.g. v1.2.0")
    ap.add_argument("--no-zip", action="store_true")
    args = ap.parse_args()

    version = normalise(args.version) if args.version else current_version()
    if args.version:
        stamp_version(version)
    BUILD.mkdir(exist_ok=True)
    make_icon(BUILD / "app.ico")
    write_version_resource(BUILD / "version_info.txt", version)
    folder = run_pyinstaller()
    if not args.no_zip:
        archive = make_zip(folder, version)
        gh_out = os.environ.get("GITHUB_OUTPUT")
        if gh_out:
            with open(gh_out, "a", encoding="utf-8") as fh:
                fh.write(f"version={version}\nzip={archive.as_posix()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
