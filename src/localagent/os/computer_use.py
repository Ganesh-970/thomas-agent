"""Phase 6: Computer Use & Desktop Automation — consent-gated screenshots, action plans, approval enforcement, audit log."""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import aiosqlite

RISKY_ACTIONS = frozenset({"click", "type", "hotkey", "delete_file", "purchase", "send_message", "launch_app"})


def capture_screen(dest_path: Path) -> dict[str, Any]:
    """Capture desktop screenshot locally using PIL ImageGrab when available (consent required by caller)."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab()
        img.save(str(dest_path))
        return {"ok": True, "path": str(dest_path), "width": img.width, "height": img.height}
    except Exception as exc:
        return {"ok": False, "error": f"Screen capture unavailable: {exc}"}


class ComputerUseService:
    """Strictly consent- and approval-gated desktop automation with full SQLite audit history."""

    def __init__(self, conn: aiosqlite.Connection, screenshots_dir: Path) -> None:
        self.conn = conn
        self.screenshots_dir = screenshots_dir
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    async def create_session(self, goal: str, consent_granted: bool = False) -> dict[str, Any]:
        sid = uuid.uuid4().hex[:10]
        now = time.time()
        await self.conn.execute(
            "INSERT INTO cu_sessions (id, goal, consent_granted, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (sid, goal.strip(), 1 if consent_granted else 0, "active" if consent_granted else "awaiting_consent", now, now),
        )
        await self.conn.commit()
        return await self.get_session(sid)

    async def set_consent(self, session_id: str, granted: bool) -> dict[str, Any]:
        status = "active" if granted else "paused"
        await self.conn.execute(
            "UPDATE cu_sessions SET consent_granted=?, status=?, updated_at=? WHERE id=?",
            (1 if granted else 0, status, time.time(), session_id),
        )
        await self.conn.commit()
        return await self.get_session(session_id)

    async def set_status(self, session_id: str, status: str) -> dict[str, Any]:
        allowed = {"active", "paused", "stopped", "completed"}
        if status not in allowed:
            raise ValueError(f"Invalid status '{status}'.")
        await self.conn.execute(
            "UPDATE cu_sessions SET status=?, updated_at=? WHERE id=?",
            (status, time.time(), session_id),
        )
        await self.conn.commit()
        return await self.get_session(session_id)

    async def record_and_execute(
        self,
        session_id: str,
        action_type: str,
        params: dict[str, Any],
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        sess = await self.get_session(session_id)
        if not sess["consent_granted"]:
            return {"ok": False, "error": "Explicit screen-capture/automation consent has NOT been granted."}
        if sess["status"] in {"paused", "stopped"}:
            return {"ok": False, "error": f"Session is currently '{sess['status']}'. Resume first."}
        if action_type in RISKY_ACTIONS and not approved:
            return {"ok": False, "error": f"Action '{action_type}' requires explicit user approval."}

        shot_path = ""
        result_text = ""
        status = "done"

        if action_type == "screenshot":
            fp = self.screenshots_dir / f"{session_id}_{int(time.time() * 1000)}.png"
            res = capture_screen(fp)
            if not res.get("ok"):
                status = "failed"
                result_text = str(res.get("error", "Capture failed"))
            else:
                shot_path = res["path"]
                # Verify captured frame visually using existing visual_debug analyzer
                try:
                    from localagent.tools.visual_debug import analyze_image

                    meta = analyze_image(Path(shot_path))
                    result_text = (
                        f"Captured {res['width']}x{res['height']} "
                        f"(brightness={meta.get('mean_brightness')}, blank={meta.get('is_blank')})"
                    )
                except Exception:
                    result_text = f"Captured {res['width']}x{res['height']} screenshot"
        elif action_type == "launch_app":
            app_name = str(params.get("app", "")).strip()
            exe = shutil.which(app_name)
            if not app_name or not exe:
                status = "failed"
                result_text = f"Application '{app_name}' not found on PATH."
            else:
                subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                result_text = f"Launched {app_name} ({exe})"
        elif action_type == "open_url":
            import webbrowser

            url = str(params.get("url", "")).strip()
            if not url.startswith(("http://", "https://")):
                status = "failed"
                result_text = "Only http:// and https:// URLs are allowed."
            else:
                webbrowser.open(url)
                result_text = f"Opened {url} in browser"
        else:
            result_text = f"Logged {action_type} on {platform.system()} (install pyautogui for raw OS mouse/keyboard dispatch)."

        await self.conn.execute(
            """
            INSERT INTO cu_actions (session_id, action_type, params_json, approved, status, screenshot_path, result_text, created_at)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (session_id, action_type, json.dumps(params), 1 if approved else 0, status, shot_path, result_text, time.time()),
        )
        await self.conn.execute("UPDATE cu_sessions SET updated_at=? WHERE id=?", (time.time(), session_id))
        await self.conn.commit()
        return {"ok": status == "done", "status": status, "screenshot_path": shot_path, "result": result_text}

    async def list_sessions(self) -> list[dict[str, Any]]:
        async with self.conn.execute("SELECT * FROM cu_sessions ORDER BY updated_at DESC LIMIT 20") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_session(self, session_id: str) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM cu_sessions WHERE id = ?", (session_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            raise KeyError(f"Computer Use session '{session_id}' not found.")
        sess = dict(row)
        async with self.conn.execute("SELECT * FROM cu_actions WHERE session_id = ? ORDER BY id DESC LIMIT 50", (session_id,)) as cur:
            arows = await cur.fetchall()
        actions = []
        for ar in arows:
            ad = dict(ar)
            ad["params"] = json.loads(ad.pop("params_json") or "{}")
            actions.append(ad)
        sess["actions"] = actions
        return sess
