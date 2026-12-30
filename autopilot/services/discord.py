"""Discord webhook client."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import requests

MAX_CONTENT = 2000


def is_webhook(url: str) -> bool:
    u = (url or "").strip().lower()
    return u.startswith(("https://discord.com/api/webhooks/", "https://discordapp.com/api/webhooks/",
                         "https://canary.discord.com/api/webhooks/", "https://ptb.discord.com/api/webhooks/"))


def send(url: str, content: str = "", image_path: Optional[str] = None,
         username: Optional[str] = None, timeout: float = 20) -> None:
    """Post a message and/or an image. Raises RuntimeError on failure."""
    if not url:
        raise ValueError("No Discord webhook URL configured")
    content = (content or "").strip()
    if len(content) > MAX_CONTENT:
        content = content[: MAX_CONTENT - 1] + "…"
    payload = {}
    if content:
        payload["content"] = content
    if username:
        payload["username"] = username
    if not payload and not image_path:
        raise ValueError("Nothing to send (empty message and no screenshot)")

    if image_path:
        p = Path(image_path)
        with open(p, "rb") as fh:
            resp = requests.post(url, data={"payload_json": json.dumps(payload)},
                                 files={"file": (p.name, fh, "image/png")}, timeout=timeout)
    else:
        resp = requests.post(url, json=payload, timeout=timeout)
    if resp.status_code not in (200, 204):
        raise RuntimeError(f"Discord returned HTTP {resp.status_code}: {resp.text[:200]}")
