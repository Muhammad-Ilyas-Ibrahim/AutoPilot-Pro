"""Discord notification action."""
from __future__ import annotations

from ..core.action import Action, ActionResult, Field, TAB_ADVANCED, register, short
from ..services import discord, storage

SEND_MODES = [("text", "Text message"), ("screenshot", "Screenshot"),
              ("both", "Text message with screenshot")]
SOURCES = [("screen", "Entire screen"), ("region", "Screen area"),
           ("last", "Last captured screenshot"), ("file", "Image file")]
WHEN = [("always", "Always"), ("last_ok", "Only if the previous action succeeded"),
        ("last_fail", "Only if the previous action failed")]


@register
class DiscordAction(Action):
    type_id = "discord"
    name = "Send Discord Message"
    category = "Notify"
    icon = "discord"
    color = "#5865F2"
    description = "Post a message or screenshot to a webhook"
    fields = [
        Field("send", "Send", "choice", "text", options=SEND_MODES),
        Field("message", "Message", "multiline", "", placeholder="Message… supports {workflow}, {time}, variables",
              visible_if={"send": ["text", "both"]}),
        Field("source", "Screenshot source", "choice", "screen", options=SOURCES,
              visible_if={"send": ["screenshot", "both"]}),
        Field("region", "Screen area", "region", None, visible_if={"source": ["region"]}),
        Field("file", "Image", "image", "", visible_if={"source": ["file"]}),
        Field("webhook", "Webhook URL", "webhook", "",
              help="Leave blank to use the default webhook from Settings."),
        Field("when", "Send", "choice", "always", TAB_ADVANCED, options=WHEN, section="Condition"),
        Field("username", "Bot name override", "text", "", TAB_ADVANCED, placeholder="AutoPilot Pro",
              section="Appearance"),
    ]

    @classmethod
    def summary(cls, p):
        if p.get("send") == "screenshot":
            return "Screenshot"
        return short(p.get("message") or "Message", 30)

    def execute(self, ctx, params):
        when = params.get("when", "always")
        if when == "last_ok" and ctx.last_result is False:
            return ActionResult.success("Skipped (previous action failed)")
        if when == "last_fail" and ctx.last_result is not False:
            return ActionResult.success("Skipped (previous action did not fail)")
        url = ctx.webhook(params.get("webhook", ""))
        if not url:
            raise ValueError("No Discord webhook configured (set one here or in Settings)")
        send = params.get("send", "text")
        msg = ctx.render(params.get("message", "")) if send in ("text", "both") else ""
        image = None
        if send in ("screenshot", "both"):
            from ..services import vision
            src = params.get("source", "screen")
            if src == "last":
                image = ctx.last_screenshot or vision.save_screenshot("discord")
            elif src == "file":
                p = storage.asset_path(params.get("file", ""))
                if not p or not p.exists():
                    raise FileNotFoundError("Image file not found")
                image = str(p)
            else:
                reg = params.get("region") if src == "region" else None
                image = vision.save_screenshot("discord", tuple(reg) if reg else None)
                ctx.last_screenshot = image
        discord.send(url, msg, image, params.get("username") or ctx.settings.get("discord_username") or None)
        return ActionResult.success("Discord message sent" + (" with screenshot" if image else ""))
