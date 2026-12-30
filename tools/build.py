"""Build the release packages for the platform it runs on.

    python tools/build.py                 # version from autopilot/__init__.py
    python tools/build.py --version v1.2.0  # stamp a version first (what CI does with the git tag)

Windows: stamp version -> app.ico -> exe version resource -> PyInstaller (AutoPilotPro.spec)
         -> dist/AutoPilotPro-<ver>-win64-setup.exe   (Inno Setup installer)
         -> dist/AutoPilotPro-<ver>-win64.zip         (portable, unzip and run)
macOS:   stamp version -> app.icns -> PyInstaller -> dist/AutoPilot Pro.app
         -> dist/AutoPilotPro-<ver>-macos-<arm64|intel>.dmg  (drag to Applications)

The installer needs Inno Setup 6 (https://jrsoftware.org/isinfo.php, or `winget install JRSoftware.InnoSetup`).
"""
from __future__ import annotations

import argparse
import os
import platform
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
IS_MAC = sys.platform == "darwin"
MAC_APP = DIST / "AutoPilot Pro.app"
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
    """Render the in-app logo (SVG) to a multi-size .ico (Windows) or .icns (macOS)."""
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
    for size in ((16, 32, 64, 128, 256, 512, 1024) if dest.suffix == ".icns" else (16, 24, 32, 48, 64, 128, 256)):
        pm = icons.logo_pixmap(ACCENTS["Blue Aura"], size)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        from io import BytesIO
        images.append(Image.open(BytesIO(bytes(buf.data()))).convert("RGBA"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.suffix == ".icns":
        images[-1].save(dest, format="ICNS", append_images=images[:-1])
    else:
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
    shutil.rmtree(MAC_APP, ignore_errors=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"), str(ROOT / "AutoPilotPro.spec")]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)
    if IS_MAC:
        out = MAC_APP
        if not (out / "Contents" / "MacOS" / "AutoPilotPro").exists():
            raise SystemExit("PyInstaller finished but AutoPilot Pro.app is missing")
    else:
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


def find_iscc():
    """Inno Setup's command-line compiler, if installed."""
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            p = Path(base) / "Inno Setup 6" / "ISCC.exe"
            if p.exists():
                return str(p)
    return None


def make_installer(folder: Path, version: str, required: bool):
    iscc = find_iscc()
    if not iscc:
        msg = ("Inno Setup 6 not found - skipping the installer. "
               "Install it (winget install JRSoftware.InnoSetup) to build AutoPilotPro-<ver>-win64-setup.exe.")
        if required:
            raise SystemExit(msg)
        print("WARNING: " + msg)
        return None
    out = DIST / f"AutoPilotPro-{version}-win64-setup.exe"
    out.unlink(missing_ok=True)
    cmd = [iscc, "/Q",
           f"/DAppVersion={version}",
           "/DAppVersionNum=" + ".".join(str(n) for n in numeric(version)),
           f"/DSourceDir={folder}",
           f"/DOutputDir={DIST}",
           f"/DIconFile={BUILD / 'app.ico'}",
           str(ROOT / "installer" / "AutoPilotPro.iss")]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)
    if not out.exists():
        raise SystemExit(f"Inno Setup finished but {out.name} is missing")
    print(f"installer -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


MAC_README = """If macOS says "AutoPilot Pro can't be opened" or "is damaged"
================================================================

AutoPilot Pro is not signed with a paid Apple Developer ID, so macOS
blocks it the first time. After dragging it to Applications:

  1. Open Applications, Control-click (right-click) AutoPilot Pro, choose Open,
     then click Open again.
     On macOS 15 or later: try to open it once, then go to System Settings >
     Privacy & Security and click "Open Anyway".

  2. If macOS still says the app is damaged, run this once in Terminal:

         xattr -dr com.apple.quarantine "/Applications/AutoPilot Pro.app"

Permissions: on first launch, allow AutoPilot Pro under System Settings >
Privacy & Security > Accessibility (mouse and keyboard) and Screen Recording
(finding widgets on screen), then quit and reopen it.

Not available on macOS: the PyDirectInput engine (Windows DirectInput).
Steps that use it run with PyAutoGUI instead.
"""


def mac_arch() -> str:
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "intel"


def make_dmg(app: Path, version: str) -> Path:
    """Drag-to-Applications disk image."""
    # PyInstaller signs ad-hoc; re-sign only if the bundle does not verify (required on Apple silicon).
    if subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)]).returncode != 0:
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    stage = BUILD / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    shutil.copytree(app, stage / app.name, symlinks=True)
    (stage / "Applications").symlink_to("/Applications")
    (stage / "Read Me First.txt").write_text(MAC_README, encoding="utf-8")
    out = DIST / f"AutoPilotPro-{version}-macos-{mac_arch()}.dmg"
    out.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", "AutoPilot Pro", "-srcfolder", str(stage),
                    "-fs", "HFS+", "-format", "UDZO", "-ov", str(out)], check=True)
    print(f"dmg -> {out} ({out.stat().st_size / 1e6:.1f} MB)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", help="version or git tag to stamp, e.g. v1.2.0")
    ap.add_argument("--no-zip", action="store_true", help="Windows: skip the portable zip")
    ap.add_argument("--no-installer", action="store_true", help="Windows: skip the Inno Setup installer")
    ap.add_argument("--require-installer", action="store_true",
                    help="Windows: fail if Inno Setup is missing (CI)")
    ap.add_argument("--no-dmg", action="store_true", help="macOS: skip the .dmg")
    args = ap.parse_args()

    version = normalise(args.version) if args.version else current_version()
    if args.version:
        stamp_version(version)
    BUILD.mkdir(exist_ok=True)
    outputs = []
    if IS_MAC:
        make_icon(BUILD / "app.icns")
        app = run_pyinstaller()
        if not args.no_dmg:
            outputs.append(make_dmg(app, version))
    else:
        make_icon(BUILD / "app.ico")
        write_version_resource(BUILD / "version_info.txt", version)
        folder = run_pyinstaller()
        if not args.no_installer:
            setup = make_installer(folder, version, args.require_installer)
            if setup:
                outputs.append(setup)
        if not args.no_zip:
            outputs.append(make_zip(folder, version))
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"version={version}\n")
    for o in outputs:
        print(f"release file: {o}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
