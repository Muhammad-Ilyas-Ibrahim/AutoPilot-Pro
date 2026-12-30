"""Open URL action."""
from __future__ import annotations

import time

from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register, short
from ..services import browser as br
from ..services import storage


@register
class OpenUrlAction(Action):
    type_id = "open_url"
    name = "Open URL"
    category = "Browser"
    icon = "globe"
    color = "#2F6BFF"
    description = "Open a web page in a browser profile"
    fields = [
        Field("url", "URL", "text", "https://", placeholder="https://example.com",
              help="Supports placeholders such as {date}."),
        Field("browser", "Browser", "choice", "chrome", options=br.BROWSERS),
        Field("profile", "Browser profile", "chrome_profile", "",
              visible_if={"browser": ["chrome", "edge", "brave"]},
              help="Profiles are read from the browser's own profile list."),
        Field("open_mode", "Open in", "choice", "new_tab", options=br.OPEN_MODES),
        Field("maximized", "Start maximized", "bool", False,
              visible_if={"browser": ["chrome", "edge", "brave"]}),
        Field("wait_after", "Wait after opening", "duration", 5.0,
              help="Fixed time to let the page load."),
        Field("verify_image", "Confirm page loaded with image", "image", "", TAB_ADVANCED,
              "Optional: the page counts as loaded only once this image appears.", section="Page load"),
        Field("load_timeout", "Page load timeout", "duration", 30.0, TAB_ADVANCED,
              "How long to wait for the confirmation image.", section="Page load"),
        Field("verify_confidence", "Match confidence", "slider", 85, TAB_ADVANCED,
              minimum=50, maximum=100, suffix="%", section="Page load"),
        Field("extra_args", "Extra browser arguments", "text", "", TAB_ADVANCED,
              placeholder="--disable-extensions", section="Browser"),
    ]

    @classmethod
    def summary(cls, p):
        return short(p.get("url") or "No URL", 32)

    def execute(self, ctx, params):
        url = ctx.render(params.get("url", "").strip())
        if not url or url in ("https://", "http://"):
            raise ValueError("No URL specified")
        b = params.get("browser", "chrome")
        exe = ctx.settings.get(f"{b}_path", "")
        msg = br.open_url(url, b, params.get("profile", ""), params.get("open_mode", "new_tab"),
                          bool(params.get("maximized")), exe, params.get("extra_args", ""))
        ctx.info(f"{msg}: {url}")

        verify = params.get("verify_image")
        if verify:
            from ..services import vision
            path = str(storage.asset_path(verify))
            timeout = float(params.get("load_timeout") or 30)
            conf = float(params.get("verify_confidence") or 85) / 100
            deadline = time.time() + timeout
            ctx.info(f"Waiting up to {timeout:g}s for the page to load…")
            while time.time() < deadline:
                ctx.check()
                if vision.locate(path, conf):
                    break
                ctx.sleep(0.5)
            else:
                return ActionResult.failure(f"Page did not load within {timeout:g}s")
        ctx.sleep(float(params.get("wait_after") or 0))
        return ActionResult.success(f"Open URL completed: {url}")
