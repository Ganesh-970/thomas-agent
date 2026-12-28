"""Safe update checker against GitHub Releases (read-only — never modifies files automatically)."""

from __future__ import annotations

import json
import urllib.request

CURRENT_VERSION = "0.3.0"
REPO = "Ganesh-970/thomas-agent"


def check_latest_release() -> dict:
    url = f"https://api.github.com/repos/{REPO}/releases/latest"
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "ThomasAgent/0.3"})
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        latest = str(data.get("tag_name", "")).lstrip("v")
        return {
            "ok": True,
            "current": CURRENT_VERSION,
            "latest": latest,
            "update_available": bool(latest and latest != CURRENT_VERSION),
            "url": data.get("html_url", f"https://github.com/{REPO}/releases"),
        }
    except Exception as exc:
        return {"ok": False, "current": CURRENT_VERSION, "error": str(exc)}


if __name__ == "__main__":
    print(json.dumps(check_latest_release(), indent=2))
