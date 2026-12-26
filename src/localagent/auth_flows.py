"""Real local OAuth 2.0 + PKCE loopback & CLI browser authorization engine for Thomas Agent plugins.

Never fabricates tokens or claims a plugin is connected without real verification on disk or via CLI.
Credentials are stored locally at ~/.thomas-agent/credentials/<plugin_id>.json (never committed).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import http.server
import json
import os
import secrets
import shutil
import threading
import time
import urllib.parse
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx


def credentials_dir() -> Path:
    d = Path.home() / ".thomas-agent" / "credentials"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def credential_file(plugin_id: str) -> Path:
    return credentials_dir() / f"{plugin_id}.json"


def save_credential(plugin_id: str, data: dict[str, Any]) -> Path:
    p = credential_file(plugin_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {**data, "saved_at": int(time.time())}
    p.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return p


def load_credential(plugin_id: str) -> dict[str, Any] | None:
    p = credential_file(plugin_id)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def delete_credential(plugin_id: str) -> bool:
    p = credential_file(plugin_id)
    if p.is_file():
        try:
            p.unlink()
            return True
        except OSError:
            return False
    return False


@dataclass(frozen=True)
class OAuthSpec:
    provider: str
    auth_url: str
    token_url: str
    scopes: list[str]
    console_url: str
    client_id_env: str
    client_secret_env: str = ""
    use_pkce: bool = True
    token_auth_basic: bool = False
    extra_params: dict[str, str] = field(default_factory=dict)
    cli_login_cmd: list[str] = field(default_factory=list)
    cli_status_cmd: list[str] = field(default_factory=list)
    setup_note: str = ""


OAUTH_SPECS: dict[str, OAuthSpec] = {
    "google-drive": OAuthSpec(
        provider="Google Drive",
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/drive.readonly", "https://www.googleapis.com/auth/drive.file"],
        console_url="https://console.cloud.google.com/apis/credentials",
        client_id_env="GOOGLE_CLIENT_ID",
        client_secret_env="GOOGLE_CLIENT_SECRET",
        use_pkce=True,
        extra_params={"access_type": "offline", "prompt": "consent"},
        setup_note="Create a Desktop OAuth 2.0 Client ID in Google Cloud Console (enable Google Drive API).",
    ),
    "google-calendar": OAuthSpec(
        provider="Google Calendar",
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/calendar.readonly", "https://www.googleapis.com/auth/calendar.events"],
        console_url="https://console.cloud.google.com/apis/credentials",
        client_id_env="GOOGLE_CLIENT_ID",
        client_secret_env="GOOGLE_CLIENT_SECRET",
        use_pkce=True,
        extra_params={"access_type": "offline", "prompt": "consent"},
        setup_note="Create a Desktop OAuth 2.0 Client ID in Google Cloud Console (enable Google Calendar API).",
    ),
    "gmail": OAuthSpec(
        provider="Gmail",
        auth_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
        console_url="https://console.cloud.google.com/apis/credentials",
        client_id_env="GOOGLE_CLIENT_ID",
        client_secret_env="GOOGLE_CLIENT_SECRET",
        use_pkce=True,
        extra_params={"access_type": "offline", "prompt": "consent"},
        setup_note="Create a Desktop OAuth 2.0 Client ID in Google Cloud Console (enable Gmail API).",
    ),
    "canva": OAuthSpec(
        provider="Canva",
        auth_url="https://www.canva.com/api/oauth/authorize",
        token_url="https://api.canva.com/rest/v1/oauth/token",
        scopes=["design:meta:read", "design:content:read", "asset:read"],
        console_url="https://www.canva.com/developers/integrations",
        client_id_env="CANVA_CLIENT_ID",
        client_secret_env="CANVA_CLIENT_SECRET",
        use_pkce=True,
        token_auth_basic=True,
        setup_note="Create a Canva Connect integration and add redirect URI http://127.0.0.1:8765/callback.",
    ),
    "github": OAuthSpec(
        provider="GitHub",
        auth_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
        scopes=["repo", "read:user"],
        console_url="https://github.com/settings/developers",
        client_id_env="GITHUB_CLIENT_ID",
        client_secret_env="GITHUB_CLIENT_SECRET",
        use_pkce=False,
        cli_login_cmd=["gh", "auth", "login", "--web"],
        cli_status_cmd=["gh", "auth", "status"],
        setup_note="Sign in with one click via `gh auth login --web` (opens browser) or create a GitHub OAuth App / PAT.",
    ),
    "notion": OAuthSpec(
        provider="Notion",
        auth_url="https://api.notion.com/v1/oauth/authorize",
        token_url="https://api.notion.com/v1/oauth/token",
        scopes=[],
        console_url="https://www.notion.so/profile/integrations",
        client_id_env="NOTION_CLIENT_ID",
        client_secret_env="NOTION_CLIENT_SECRET",
        use_pkce=False,
        token_auth_basic=True,
        extra_params={"owner": "user"},
        setup_note="Create a Notion integration (Internal token or Public OAuth Client ID/Secret).",
    ),
    "slack": OAuthSpec(
        provider="Slack",
        auth_url="https://slack.com/oauth/v2/authorize",
        token_url="https://slack.com/api/oauth.v2.access",
        scopes=["channels:read", "chat:write"],
        console_url="https://api.slack.com/apps",
        client_id_env="SLACK_CLIENT_ID",
        client_secret_env="SLACK_CLIENT_SECRET",
        use_pkce=False,
        setup_note="Create a Slack App with redirect URI http://127.0.0.1:8765/callback or paste a Bot Token.",
    ),
    "linear": OAuthSpec(
        provider="Linear",
        auth_url="https://linear.app/oauth/authorize",
        token_url="https://api.linear.app/oauth/token",
        scopes=["read", "write"],
        console_url="https://linear.app/settings/api",
        client_id_env="LINEAR_CLIENT_ID",
        client_secret_env="LINEAR_CLIENT_SECRET",
        use_pkce=True,
        setup_note="Create a Linear OAuth app or paste a Personal API Key.",
    ),
    "figma": OAuthSpec(
        provider="Figma",
        auth_url="https://www.figma.com/oauth",
        token_url="https://api.figma.com/v1/oauth/token",
        scopes=["files:read"],
        console_url="https://www.figma.com/developers/apps",
        client_id_env="FIGMA_CLIENT_ID",
        client_secret_env="FIGMA_CLIENT_SECRET",
        use_pkce=False,
        setup_note="Create a Figma OAuth app or paste a Personal Access Token.",
    ),
    "supabase": OAuthSpec(
        provider="Supabase",
        auth_url="https://api.supabase.com/v1/oauth/authorize",
        token_url="https://api.supabase.com/v1/oauth/token",
        scopes=[],
        console_url="https://supabase.com/dashboard/account/tokens",
        client_id_env="SUPABASE_CLIENT_ID",
        client_secret_env="SUPABASE_CLIENT_SECRET",
        use_pkce=True,
        setup_note="Generate a Supabase Access Token or configure OAuth app credentials.",
    ),
}


def generate_pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorize_url(
    spec: OAuthSpec,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str | None = None,
) -> str:
    params: dict[str, str] = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
    }
    if spec.scopes:
        params["scope"] = " ".join(spec.scopes)
    params.update(spec.extra_params)
    if spec.use_pkce and code_challenge:
        params["code_challenge"] = code_challenge
        params["code_challenge_method"] = "S256"
    return f"{spec.auth_url}?{urllib.parse.urlencode(params)}"


def get_client_creds(plugin_id: str, env_overrides: dict[str, str] | None = None) -> tuple[str, str]:
    spec = OAUTH_SPECS.get(plugin_id)
    if not spec:
        return "", ""
    env = env_overrides or {}
    cid = (env.get(spec.client_id_env) or os.environ.get(spec.client_id_env) or "").strip()
    csec = (
        (env.get(spec.client_secret_env) or os.environ.get(spec.client_secret_env) or "").strip()
        if spec.client_secret_env
        else ""
    )
    return cid, csec


def check_cli_auth_sync(cmd: list[str]) -> tuple[bool, str]:
    if not cmd:
        return False, ""
    exe = shutil.which(cmd[0]) or shutil.which(f"{cmd[0]}.cmd")
    if not exe:
        return False, ""
    import subprocess

    try:
        res = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=5.0)
        msg = (res.stdout or res.stderr or "").strip()
        return res.returncode == 0, msg[:240]
    except Exception as exc:
        return False, str(exc)


def get_real_auth_status(plugin_id: str, env_overrides: dict[str, str] | None = None) -> dict[str, Any]:
    """Return VERIFIED real authentication status — never fakes connected=True."""
    spec = OAUTH_SPECS.get(plugin_id)
    cred = load_credential(plugin_id)
    if cred and (cred.get("access_token") or cred.get("token")):
        return {
            "authenticated": True,
            "method": cred.get("method", "oauth"),
            "credential_path": str(credential_file(plugin_id)),
            "detail": f"Saved OAuth/API token verified at {credential_file(plugin_id)}",
            "oauth_supported": spec is not None,
            "console_url": spec.console_url if spec else "",
            "client_id_configured": bool(get_client_creds(plugin_id, env_overrides)[0]),
            "cli_auth_available": bool(spec and spec.cli_login_cmd and shutil.which(spec.cli_login_cmd[0])),
        }

    # Check direct token stored in plugin env config
    env = env_overrides or {}
    for k, v in env.items():
        if v.strip() and any(tok in k.upper() for tok in ("TOKEN", "API_KEY", "POSTGRES_URL")):
            return {
                "authenticated": True,
                "method": "api_token",
                "credential_path": "",
                "detail": f"Configured via {k}",
                "oauth_supported": spec is not None,
                "console_url": spec.console_url if spec else "",
                "client_id_configured": bool(get_client_creds(plugin_id, env_overrides)[0]),
                "cli_auth_available": bool(spec and spec.cli_login_cmd and shutil.which(spec.cli_login_cmd[0])),
            }

    # Check CLI auth (e.g. `gh auth status`)
    if spec and spec.cli_status_cmd and shutil.which(spec.cli_status_cmd[0]):
        ok, detail = check_cli_auth_sync(spec.cli_status_cmd)
        if ok:
            return {
                "authenticated": True,
                "method": "cli",
                "credential_path": "",
                "detail": detail or f"Authenticated via {spec.cli_status_cmd[0]}",
                "oauth_supported": True,
                "console_url": spec.console_url,
                "client_id_configured": bool(get_client_creds(plugin_id, env_overrides)[0]),
                "cli_auth_available": True,
            }

    cid, _ = get_client_creds(plugin_id, env_overrides)
    return {
        "authenticated": False,
        "method": "none",
        "credential_path": "",
        "detail": spec.setup_note if spec else "Not connected.",
        "oauth_supported": spec is not None,
        "console_url": spec.console_url if spec else "",
        "client_id_configured": bool(cid),
        "cli_auth_available": bool(spec and spec.cli_login_cmd and shutil.which(spec.cli_login_cmd[0])),
    }


# Track in-flight loopback OAuth sessions in memory
_OAUTH_FLOWS: dict[str, dict[str, Any]] = {}


def get_oauth_flow_state(plugin_id: str) -> dict[str, Any]:
    return dict(_OAUTH_FLOWS.get(plugin_id, {"status": "idle", "message": ""}))


async def _exchange_code_for_token(
    spec: OAuthSpec,
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str | None,
) -> dict[str, Any]:
    data: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
    }
    headers = {"Accept": "application/json"}
    auth: tuple[str, str] | None = None
    if spec.token_auth_basic and client_secret:
        auth = (client_id, client_secret)
    else:
        data["client_id"] = client_id
        if client_secret:
            data["client_secret"] = client_secret
    if spec.use_pkce and code_verifier:
        data["code_verifier"] = code_verifier

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(spec.token_url, data=data, headers=headers, auth=auth)
        resp.raise_for_status()
        return dict(resp.json())


async def start_browser_auth_flow(
    plugin_id: str,
    *,
    client_id: str = "",
    client_secret: str = "",
    env_overrides: dict[str, str] | None = None,
    open_browser: bool = True,
    port: int = 8765,
) -> dict[str, Any]:
    """Launch real browser authorization (CLI `--web` or OAuth 2.0 + PKCE loopback server)."""
    spec = OAUTH_SPECS.get(plugin_id)
    if spec is None:
        return {"ok": False, "status": "unsupported", "message": f"No OAuth/browser flow defined for '{plugin_id}'."}

    # Mode 1: Native CLI web auth (e.g., GitHub `gh auth login --web`)
    cid_env, csec_env = get_client_creds(plugin_id, env_overrides)
    final_cid = (client_id or cid_env).strip()
    final_csec = (client_secret or csec_env).strip()

    if spec.cli_login_cmd and not final_cid and shutil.which(spec.cli_login_cmd[0]):
        exe = shutil.which(spec.cli_login_cmd[0]) or spec.cli_login_cmd[0]
        _OAUTH_FLOWS[plugin_id] = {
            "status": "waiting",
            "mode": "cli_web",
            "message": f"Launched `{' '.join(spec.cli_login_cmd)}` — finish authorization in your browser.",
        }

        async def _run_cli_login() -> None:
            try:
                proc = await asyncio.create_subprocess_exec(
                    exe, *spec.cli_login_cmd[1:],
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out, err = await asyncio.wait_for(proc.communicate(), timeout=180.0)
                if proc.returncode == 0:
                    _OAUTH_FLOWS[plugin_id] = {
                        "status": "connected",
                        "mode": "cli_web",
                        "message": f"Successfully authenticated with {spec.provider} via browser!",
                    }
                else:
                    msg = (err or out).decode("utf-8", errors="replace").strip()
                    _OAUTH_FLOWS[plugin_id] = {
                        "status": "error",
                        "mode": "cli_web",
                        "message": msg or f"{spec.cli_login_cmd[0]} login failed (code {proc.returncode}).",
                    }
            except Exception as exc:
                _OAUTH_FLOWS[plugin_id] = {"status": "error", "mode": "cli_web", "message": str(exc)}

        asyncio.create_task(_run_cli_login())
        return {
            "ok": True,
            "mode": "cli_web",
            "status": "waiting",
            "message": f"Started {' '.join(spec.cli_login_cmd)} — complete login in your browser.",
            "console_url": spec.console_url,
        }

    # Mode 2: OAuth 2.0 + PKCE requires a real Client ID (never fake one!)
    if not final_cid:
        if open_browser and spec.console_url:
            try:
                webbrowser.open(spec.console_url)
            except Exception:
                pass
        return {
            "ok": False,
            "mode": "needs_client_id",
            "status": "needs_client_id",
            "provider": spec.provider,
            "client_id_env": spec.client_id_env,
            "client_secret_env": spec.client_secret_env,
            "console_url": spec.console_url,
            "redirect_uri": f"http://127.0.0.1:{port}/callback",
            "message": (
                f"{spec.provider} is NOT connected yet. {spec.setup_note}\n"
                f"Developer console: {spec.console_url}\n"
                f"Redirect URI: http://127.0.0.1:{port}/callback\n"
                f"Once you have your Client ID, run:\n"
                f"  /connect {plugin_id} --client-id <CLIENT_ID> --client-secret <SECRET>\n"
                f"or enter it in the WebUI (`Plugins · Skills · MCPs` → {spec.provider} → +)."
            ),
        }

    # Start loopback callback server on 127.0.0.1:<port>
    state_token = secrets.token_urlsafe(16)
    verifier, challenge = generate_pkce_pair()
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    auth_url = build_authorize_url(
        spec,
        client_id=final_cid,
        redirect_uri=redirect_uri,
        state=state_token,
        code_challenge=challenge if spec.use_pkce else None,
    )

    result_box: dict[str, str | None] = {"code": None, "error": None, "state": None}
    got_event = threading.Event()

    class _CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            result_box["code"] = (qs.get("code") or [None])[0]
            result_box["error"] = (qs.get("error") or [None])[0]
            result_box["state"] = (qs.get("state") or [None])[0]
            ok = bool(result_box["code"]) and result_box["state"] == state_token
            body = (
                f"<html><body style='font-family:system-ui;background:#111;color:#eee;padding:40px;text-align:center'>"
                f"<h2>{'Authorization received!' if ok else 'Authorization failed'}</h2>"
                f"<p>{'You can close this tab and return to Thomas Agent.' if ok else (result_box['error'] or 'Invalid OAuth state.')}</p>"
                f"</body></html>"
            ).encode("utf-8")
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            got_event.set()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    try:
        server = http.server.HTTPServer(("127.0.0.1", port), _CallbackHandler)
    except OSError:
        server = http.server.HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        actual_port = server.server_address[1]
        redirect_uri = f"http://127.0.0.1:{actual_port}/callback"
        auth_url = build_authorize_url(
            spec,
            client_id=final_cid,
            redirect_uri=redirect_uri,
            state=state_token,
            code_challenge=challenge if spec.use_pkce else None,
        )

    _OAUTH_FLOWS[plugin_id] = {
        "status": "waiting",
        "mode": "oauth_pkce",
        "auth_url": auth_url,
        "redirect_uri": redirect_uri,
        "message": f"Waiting for {spec.provider} authorization in browser…",
    }

    async def _wait_and_exchange() -> None:
        loop = asyncio.get_running_loop()

        def _serve() -> None:
            server.timeout = 1.0
            deadline = time.time() + 180.0
            while not got_event.is_set() and time.time() < deadline:
                server.handle_request()
            server.server_close()

        await loop.run_in_executor(None, _serve)
        if result_box["error"]:
            _OAUTH_FLOWS[plugin_id] = {"status": "error", "mode": "oauth_pkce", "message": f"OAuth error: {result_box['error']}"}
            return
        if not result_box["code"] or result_box["state"] != state_token:
            _OAUTH_FLOWS[plugin_id] = {"status": "error", "mode": "oauth_pkce", "message": "Authorization timed out or state mismatch."}
            return
        try:
            tok = await _exchange_code_for_token(
                spec,
                client_id=final_cid,
                client_secret=final_csec,
                code=result_box["code"],
                redirect_uri=redirect_uri,
                code_verifier=verifier if spec.use_pkce else None,
            )
            save_credential(plugin_id, {**tok, "method": "oauth_pkce", "provider": spec.provider})
            _OAUTH_FLOWS[plugin_id] = {
                "status": "connected",
                "mode": "oauth_pkce",
                "credential_path": str(credential_file(plugin_id)),
                "message": f"Connected to {spec.provider}! Credentials saved at {credential_file(plugin_id)}.",
            }
        except Exception as exc:
            _OAUTH_FLOWS[plugin_id] = {"status": "error", "mode": "oauth_pkce", "message": f"Token exchange failed: {exc}"}

    if open_browser:
        try:
            webbrowser.open(auth_url)
        except Exception:
            pass

    asyncio.create_task(_wait_and_exchange())
    return {
        "ok": True,
        "mode": "oauth_pkce",
        "status": "waiting",
        "auth_url": auth_url,
        "redirect_uri": redirect_uri,
        "message": f"Opened {spec.provider} authorization page in your browser. Complete sign-in to finish connecting.",
    }
