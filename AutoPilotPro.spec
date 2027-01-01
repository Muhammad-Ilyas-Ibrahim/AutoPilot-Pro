# PyInstaller spec - one-folder (onedir) windowed build, for Windows and macOS.
#
#   python tools/build.py            (recommended: stamps the version, makes the icon, packages)
#   pyinstaller AutoPilotPro.spec    (plain build; expects build/app.ico (Windows) or build/app.icns (macOS))
#
# Output on Windows: dist/AutoPilotPro/AutoPilotPro.exe with its _internal folder.
# Output on macOS:   dist/AutoPilot Pro.app
import os
import re
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
IS_MAC = sys.platform == "darwin"
ICON = ROOT / "build" / ("app.icns" if IS_MAC else "app.ico")
VERSION_FILE = ROOT / "build" / "version_info.txt"
VERSION = re.search(r'^__version__ = "([^"]*)"', (ROOT / "autopilot" / "__init__.py").read_text(encoding="utf-8"),
                    re.M).group(1)
# Oldest macOS the app supports; CI sets it per architecture and checks every bundled binary against it.
MIN_MACOS = os.environ.get("MACOSX_DEPLOYMENT_TARGET", "11.0")
VERSION_NUM = re.match(r"\d+(?:\.\d+){0,2}", VERSION).group(0)     # macOS wants plain 1.2.3

# Only the public sample images ship. Private files (also git-ignored) are never bundled,
# even when they exist in a local checkout.
PRIVATE = {"zoom_url.txt", "MeetingJoined_Sign_2.png"}
datas = [(str(p), "samples/images") for p in sorted((ROOT / "samples" / "images").glob("*.png"))
         if p.name not in PRIVATE]

hiddenimports = [
    # actions are imported dynamically by autopilot.actions
    "autopilot.actions.flow", "autopilot.actions.browser", "autopilot.actions.vision",
    "autopilot.actions.input", "autopilot.actions.notify", "autopilot.actions.system",
    "autopilot.actions.conditions",
    # pyautogui loads these lazily
    "pyscreeze", "pymsgbox", "pytweening", "mouseinfo",
    "cv2", "PyQt5.QtSvg", "PyQt5.QtNetwork",
]
if IS_MAC:
    # pyautogui's macOS backend and the clipboard helper (PyDirectInput is Windows only).
    hiddenimports += ["pyautogui._pyautogui_osx", "Quartz", "AppKit", "pyperclip"]
else:
    hiddenimports += ["pygetwindow", "pydirectinput"]

excludes = ["tkinter", "matplotlib", "pandas", "scipy", "IPython", "pytest", "PyQt5.QtWebEngineWidgets",
            "PyQt5.QtWebEngineCore", "PyQt5.QtQml", "PyQt5.QtQuick", "PyQt5.QtMultimedia",
            "PyQt5.QtBluetooth", "PyQt5.QtLocation", "PyQt5.QtSql", "PyQt5.QtTest"]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
# Large libraries the app never uses (video codecs, software OpenGL, Qt Quick/QML, AVIF).
DROP = ("opencv_videoio_ffmpeg", "opengl32sw", "qt5quick", "qt5qml", "qt5qmlmodels", "qt5designer",
        "qt5multimedia", "qt5websockets", "qt5bluetooth", "qt5location", "qt5sql", "qt5test",
        "qt5positioning", "qt5sensors", "qt5serialport", "_avif")
a.binaries = [b for b in a.binaries if not any(d in Path(b[0]).name.lower() for d in DROP)]
a.datas = [d for d in a.datas if Path(d[0]).name not in PRIVATE]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AutoPilotPro",
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON) if ICON.exists() else None,
    version=str(VERSION_FILE) if VERSION_FILE.exists() and not IS_MAC else None,
    upx=False,
    argv_emulation=False,
    target_arch=None,               # the architecture of the Python that builds it
    codesign_identity=None,         # ad-hoc signature (no Apple Developer ID)
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="AutoPilotPro",
    upx=False,
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="AutoPilot Pro.app",
        icon=str(ICON) if ICON.exists() else None,
        bundle_identifier="com.autopilotpro.app",
        version=VERSION_NUM,
        info_plist={
            "CFBundleName": "AutoPilot Pro",
            "CFBundleDisplayName": "AutoPilot Pro",
            "CFBundleShortVersionString": VERSION_NUM,
            "CFBundleVersion": VERSION_NUM,
            "LSMinimumSystemVersion": MIN_MACOS,
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "NSAppleEventsUsageDescription": "AutoPilot Pro sends keystrokes and clicks to run your automations.",
            "NSDesktopFolderUsageDescription": "AutoPilot Pro saves screenshots where you choose.",
            "NSDocumentsFolderUsageDescription": "AutoPilot Pro opens and saves workflow files.",
        },
    )
