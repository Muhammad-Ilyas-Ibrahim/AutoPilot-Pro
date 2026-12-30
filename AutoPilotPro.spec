# PyInstaller spec - one-folder (onedir) windowed build.
#
#   python tools/build.py            (recommended: stamps the version, makes the icon, zips)
#   pyinstaller AutoPilotPro.spec    (plain build; expects build/app.ico and build/version_info.txt)
#
# Output: dist/AutoPilotPro/AutoPilotPro.exe with its _internal folder.
from pathlib import Path

ROOT = Path(SPECPATH)
ICON = ROOT / "build" / "app.ico"
VERSION_FILE = ROOT / "build" / "version_info.txt"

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
    "pyscreeze", "pymsgbox", "pytweening", "mouseinfo", "pygetwindow",
    "pydirectinput", "cv2", "PyQt5.QtSvg", "PyQt5.QtNetwork",
]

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
    version=str(VERSION_FILE) if VERSION_FILE.exists() else None,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="AutoPilotPro",
    upx=False,
)
