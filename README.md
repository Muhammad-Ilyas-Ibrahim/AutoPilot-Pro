# AutoPilot Pro

A visual desktop automation builder for Windows and macOS, written in Python and PyQt5.
You chain steps into a flow on a canvas: open URLs in a chosen Chrome profile, find widgets on screen,
click, type, watch for changes and send Discord messages. Flows can branch, retry and handle errors.
You can run them on demand, on a schedule or when Windows starts. You don't write any code or batch files.

![The workflow editor: steps on the canvas, the selected step's settings on the right, the execution log below](docs/screenshots/editor-find-widget.png)

## Screenshots

| | |
|---|---|
| ![If Condition step with image conditions](docs/screenshots/editor-if-condition.png) | ![Monitor Screen step in the dark theme](docs/screenshots/editor-monitor-dark.png) |
| **If Condition**: branch on images being visible, previous results, variables, time or weekday | **Monitor Screen** (dark theme): watch an area and react when it changes |
| ![Send Discord Message step in the dark theme](docs/screenshots/editor-discord-dark.png) | ![Schedules page](docs/screenshots/schedules.png) |
| **Send Discord Message**: text, a screenshot or both, with `{placeholders}` | **Schedules**: at login, once, daily, on weekdays or every N minutes, with active hours |
| ![Execution Logs page](docs/screenshots/history.png) | ![Settings page](docs/screenshots/settings.png) |
| **Execution Logs**: every run, step by step, with duration and status | **Settings**: light/dark mode, six colour themes, Discord webhook, input engines, fail-safe |

## Install

Download from the GitHub **Releases** page. Python is not needed.

| System | File | How |
|---|---|---|
| Windows 10/11 | `AutoPilotPro-<ver>-win64-setup.exe` | Run the installer. It installs for your user (no admin needed), adds a Start menu entry and an uninstaller. |
| Windows, portable | `AutoPilotPro-<ver>-win64.zip` | Unzip anywhere and run `AutoPilotPro.exe`. |
| Mac with Apple silicon (M1 and later), macOS 11+ | `AutoPilotPro-<ver>-macos-arm64.dmg` | Open the dmg and drag **AutoPilot Pro** to Applications. |
| Mac with Intel, macOS 12+ | `AutoPilotPro-<ver>-macos-intel.dmg` | Same as above. |

**First launch on macOS.** The app is not notarised by Apple, so the first time you open it, Control-click
it in Applications, choose **Open**, then click **Open** again. On macOS 15 or later, use
System Settings → Privacy & Security → **Open Anyway**. Then allow AutoPilot Pro under System Settings →
Privacy & Security → **Accessibility** (mouse and keyboard) and **Screen Recording** (finding widgets), and
reopen it. The app reminds you if a permission is missing.

### Windows and macOS differences

Everything works on Windows exactly as before. On macOS:

| Feature | macOS |
|---|---|
| PyDirectInput engine (typing, keys, mouse) | **Disabled**: it uses Windows DirectInput. It is shown greyed out as "Windows only". A step made on Windows that uses it runs with PyAutoGUI and logs a warning. |
| Clipboard paste, "Clear existing text first", "Reuse current tab" | Use ⌘ instead of Ctrl. |
| Press Keys | `cmd`, `win` and `super` mean ⌘; `option`/`alt` mean ⌥. `ctrl` stays Control. |
| Find Widget / screenshots / Watch for change | Main display only. Retina captures are scaled to screen points, so found positions click correctly. |
| Start at login / startup schedules | A login item (`~/Library/LaunchAgents/com.autopilotpro.startup.plist`). |
| Integrated title bar | Native macOS window frame. |
| Background icon | Menu bar instead of the system tray. |

## Run from source

```bat
pip install -r requirements.txt
python main.py
```

You can also double-click **`AutoPilot Pro.bat`**, which starts the app without a console window.
On macOS use `python3 main.py`. The first time, macOS asks for the Accessibility and Screen Recording permissions.

The **Zoom Meeting Joiner** sample reads its meeting link from `samples/zoom_url.txt`.
That file is private, because the link contains the meeting password, so it is git-ignored and never packaged.
Create it with the link on one line. Without it the sample uses a placeholder URL.
`samples/images/MeetingJoined_Sign_2.png` shows a Zoom display name, so it is also kept out of git and builds.
The sample works without it.

| Command | What it does |
|---|---|
| `python main.py` | Opens the app. If it is already running, the existing window comes to the front. |
| `python main.py --startup` | Starts in the tray and fires *startup* schedules. Windows uses this at login. |
| `python main.py --run "Zoom Meeting Joiner"` | Runs one workflow with no window and prints the log. The exit code is 0 on success. |

## Building a workflow

* **Add steps** with the toolbar on the left of the canvas, the `…` menu, or the right-click menu of a step
  (*Insert step after*). A new step goes after the selected step and is wired in automatically.
* **Connect** by dragging from a step's bottom port onto another step. If you drop on empty canvas, a menu
  opens to create the next step there.
* **Ctrl+V** with a screenshot on the clipboard (for example after Win+Shift+S) does one of two things:
  * if the selected step has an image field, the screenshot is pasted into that field;
  * otherwise a new *Find Widget* step is created using the screenshot.

  You can also drag image files onto the canvas.
* **Capture Screen** freezes the screen so you can drag around the widget you want. **Crop** trims a
  pasted image.
* **Test action** in the inspector runs only the selected step.
* Canvas controls:
  * **Zoom:** mouse wheel.
  * **Pan:** middle-drag or Space+drag.
  * **Tidy layout:** Ctrl+L.
  * **Fit to view:** Ctrl+0.
  * **Undo / redo:** Ctrl+Z / Ctrl+Y.

### Steps

| Category | Step | Highlights |
|---|---|---|
| Browser | **Open URL** | Chrome, Edge or Brave **profile** picker (read from the browser's own profile list). Open in a new tab, a new window, incognito, an app window, or the current tab. Optional "page loaded" confirmation image with a timeout. |
| Vision | **Find Widget** | Five modes: *Detect only* (True/False), *Detect and Move*, *Detect and Click*, *Detect and Notify* (Discord, with an optional screenshot), and *Wait until gone*. Also: match confidence, timeout, search interval, left/right/middle click, single/double/triple click, click offset, search area, multi-scale matching. |
| Vision | **Monitor Screen** | Watches an area or image every N seconds. It fires on screen change, on an image appearing or disappearing, or on a difference from a reference image. Sensitivity and maximum duration are configurable, with optional Discord + screenshot. To keep monitoring continuously, connect *Changed* back into the step. |
| Input | **Type Text** | Engine: **PyAutoGUI**, **PyDirectInput** or clipboard paste (handles any Unicode). Keystroke delay, clear-first, press Enter, `{placeholders}`. |
| Input | **Press Keys**, **Mouse Action** | Shortcuts such as `ctrl+l`; click / move / scroll / drag at a picked point. Both engines are available. |
| Notify | **Send Discord Message** | Text, a screenshot, or both. The screenshot can be the whole screen, an area, the last capture or a file. Optional "only if the previous step failed/succeeded". |
| Flow | **If Condition** | AND / OR across these conditions: image visible / not visible, previous result, variable comparison, time window, weekday. *Keep checking for up to N s* and NOT are available. |
| Flow | **Wait**, **Retry**, **Run Workflow**, **Stop Workflow** | **Retry** loops back a limited number of times and then follows *Give up*. **Run Workflow** executes another saved workflow. |
| System / Data | **Take Screenshot**, **Run Program**, **Set Variable**, **Log Message** | |

### Error handling (every step)

Each step has an *Error Handling* tab with these settings:

* **Retry attempts** and a delay between them.
* **When the action fails**, after retries are used up:
  * follow the failure branch;
  * continue;
  * stop as failed;
  * stop as completed;
  * run another workflow.
* A separate policy for exceptions.
* An optional **Discord alert with a screenshot** on failure.

The *Advanced* tab adds delays before and after the step.

Text fields accept placeholders: `{workflow} {node} {date} {time} {datetime} {weekday} {last_error}`.
Variables from *Set Variable* also work, as do the values Find Widget sets: `{found_x} {found_y}`.

## Scheduling

On the Schedules page, choose one of these triggers:

* At Windows startup / login
* Once
* Every day
* Selected weekdays
* Every N minutes

Each schedule can also have **active hours**, a **startup delay** and an **enabled** toggle.
A startup schedule registers AutoPilot Pro under `HKCU\…\Run`, so it launches at login, minimised to the tray.
When you remove the last startup schedule, the registration is removed too.

The built-in sample **Zoom Meeting Joiner** recreates `JoinMeeting.py` step for step. It comes with a startup
schedule set to *weekdays, 10:45–12:15, 30 s after login*, which is the same logic as
`zoom-startup-check.bat`. That schedule starts **disabled** so it doesn't run alongside your existing batch
file. Switch it on, then remove the old batch file from Windows startup.

Closing the window keeps the app in the tray so schedules keep firing. Right-click the tray icon to quit.
A run that comes due while another is active is queued.

## Data

Everything is stored in `%APPDATA%\AutoPilotPro` (Windows) or `~/Library/Application Support/AutoPilotPro` (macOS).
Uninstalling keeps this folder, so your workflows survive a reinstall.

* `workflows/*.json` — one readable JSON file per workflow
* `assets/` — reference images
* `schedules.json`
* `settings.json`
* `history/runs.jsonl`

**Export** writes a self-contained `.apflow` file with the images embedded. **Import** restores it on any machine.
Set the `AUTOPILOT_DATA_DIR` environment variable to keep the data somewhere else, for example on a USB stick.

**Fail-safe:** to abort a run instantly, slam the mouse into a screen corner. You can turn this off in Settings.

## Architecture

```
autopilot/
  core/        workflow graph model, action plugin API (Field schema), Qt-free engine, run context
  actions/     built-in steps (flow, browser, vision, input, notify, system) – one class each
  services/    vision (OpenCV), input_control (pyautogui/pydirectinput), browser profiles,
               discord, storage (repo/settings/history), scheduler rules, login startup
  compat.py    what the OS supports (Windows-only features shown disabled on macOS)
  ui/          theme tokens + QSS, SVG icon set, canvas, inspector, panels, pages, run manager
main.py        entry point (GUI, --startup, --run)
tests/         pytest suite (engine, conditions, scheduler, storage, services with fakes, off-screen UI)
tools/build.py PyInstaller build: Windows installer + zip, macOS .app + .dmg
installer/     Inno Setup script for the Windows installer
```

* The **engine** is plain Python with no Qt dependency. It runs on a `QThread`, and progress reaches the UI
  through Qt signals, so the UI never freezes. Pause, resume and stop are honoured inside every wait.
* **Adding a step** means writing one `@register`-decorated `Action` subclass that declares `fields` and
  `outputs`. The palette, the inspector form, the defaults, saving and the error handling all come from that.
  No UI code is needed:

```python
@register
class BeepAction(Action):
    type_id, name, category, icon, color = "beep", "Beep", "System", "bell", "#475467"
    fields = [Field("times", "Times", "int", 1, minimum=1, maximum=10)]

    def execute(self, ctx, params):
        import winsound
        for _ in range(params["times"]):
            winsound.Beep(880, 150); ctx.sleep(0.1)
        return ActionResult.success("Beeped")
```

## Screen sizes and scaling

The window adapts to its logical size, so it handles both the resolution and the Windows display scaling
(100 %, 125 %, 150 % and more):

* The sidebar collapses to icons below 1400 px.
* The title bar sheds its labels in steps.
* The workflow list hides below 1180 px. The layers button brings it back.
* The log panel keeps about a quarter of the height.
* Dialogs are never larger than the screen.

The window position and size are remembered, and the window is moved back onto a screen if a monitor was removed.
Icons are rendered for the densest monitor.
Screen capture uses one overlay per monitor, so selections are pixel-exact on mixed-DPI setups.

## Development

```bat
pip install -r requirements-dev.txt
pre-commit install            # run lint + tests before every commit
python -m pytest              # whole suite (about 30 s)
pre-commit run --all-files    # everything CI runs
```

The tests never touch your real data, registry, mouse, keyboard, browser or Discord:

* `tests/conftest.py` points `AUTOPILOT_DATA_DIR` at a temp folder and fakes the Windows Run key.
* Device-facing code runs against fakes.
* The UI renders off-screen (`QT_QPA_PLATFORM=offscreen`).

One test (marked `screen`) reads the real desktop. It is skipped when `CI` or `AUTOPILOT_SKIP_SCREEN` is set.

The pre-commit hooks:

* whitespace, end-of-file, YAML/TOML/JSON, merge-conflict and large-file checks
* ruff
* a block on Discord webhook URLs and on the private sample files
* the pytest suite

## CI and releases

| Workflow | Trigger | What it does |
|---|---|---|
| `.github/workflows/pre-commit.yml` | push to any branch, pull requests | Runs every pre-commit hook, including the tests, on Windows with Python 3.12 and 3.13, plus the tests on macOS |
| `.github/workflows/release.yml` | **only** a pushed tag `v*` | Windows: tests → build → exe and installer smoke tests. macOS (Apple silicon and Intel): tests → .app → smoke test → dmg. Then one GitHub Release with the installer, zip and both dmgs |

To release:

```bat
git tag v1.1.1
git push origin v1.1.1
```

The version is taken from the tag. The build writes it into `autopilot/__init__.py` and the exe's file properties.
A tag with a suffix (`v1.1.1-beta.1`) is published as a pre-release.

To build locally:

```bat
python tools\build.py
```

On Windows this produces `dist\AutoPilotPro\AutoPilotPro.exe`, `dist\AutoPilotPro-<version>-win64.zip` and,
if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed (`winget install JRSoftware.InnoSetup`),
the installer `dist\AutoPilotPro-<version>-win64-setup.exe`.

On a Mac, `python3 tools/build.py` produces `dist/AutoPilot Pro.app` and
`dist/AutoPilotPro-<version>-macos-<arm64|intel>.dmg` for the Mac's own architecture.
A Mac cannot build the Windows files and Windows cannot build the Mac ones. CI builds all of them.

## Keywords

#AutoPilotPro #AutoPilot-Pro #DesktopAutomation #AutomationSoftware #NoCodeAutomation #VisualAutomation #WorkflowAutomation #WorkflowBuilder #RPA #RoboticProcessAutomation #TaskAutomation #TaskScheduler #AutoClicker #ImageRecognition #ScreenAutomation #ScreenMonitor #OpenCV #PyAutoGUI #PyDirectInput #PyQt5 #PythonApplication #ChromeAutomation #BrowserAutomation #DiscordNotifications #DiscordWebhook #ZoomAutomation #AutoJoinZoom #WindowsAutomation #macOSAutomation #WindowsSoftware #OpenSourceSoftware
