"""CLI entrypoints for LocalAgent (TUI, Web UI, Bench, Setup, Doctor)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from localagent.config import load_config


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="localagent",
        description="LocalAgent — fully local, subscription-free, uncensored AI agent app.",
    )
    p.add_argument("--cwd", type=str, default=None, help="Initial working directory / project root.")
    p.add_argument("--mode", choices=["normal", "plan"], default=None, help="Start mode.")
    p.add_argument("--model", type=str, default=None, help="Initial model alias (e.g. coder:fast).")
    p.add_argument("--auto-approve", action="store_true", help="Auto-approve non-destructive actions.")
    p.add_argument("--config", type=str, default=None, help="Path to localagent.toml.")

    sub = p.add_subparsers(dest="command")
    sub.add_parser("tui", help="Launch terminal UI (default).")
    web_p = sub.add_parser("web", help="Launch local web/desktop UI server.")
    web_p.add_argument("--port", type=int, default=None, help="Web UI server port (default 8091).")
    web_p.add_argument("--desktop", action="store_true", help="Open in native pywebview window if installed.")
    sub.add_parser("bench", help="Run latency and throughput benchmarks.")
    sub.add_parser("doctor", help="Inspect hardware, binaries, and local models.")
    sub.add_parser("server", help="Start only the llama-swap model server on 127.0.0.1:8090.")
    pull_p = sub.add_parser("pull", help="Explicitly download a GGUF/model from Hugging Face.")
    pull_p.add_argument("repo", help="Hugging Face repo id (e.g. bartowski/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF).")
    pull_p.add_argument("--file", dest="filename", default=None, help="Specific GGUF filename.")
    pull_p.add_argument("--alias", default=None, help="Assign model alias (coder, architect, embed, rerank).")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    cwd = Path(args.cwd).expanduser().resolve() if args.cwd else Path.cwd()

    cmd = args.command or "tui"
    if cmd == "doctor":
        from localagent.hardware import probe_hardware
        from localagent.server.backend import detect_binaries

        hw = probe_hardware()
        bins = detect_binaries(cfg)
        print(json.dumps({"hardware": hw.to_dict(), "binaries": bins}, indent=2))
        return 0

    if cmd == "bench":
        from localagent.bench import run_cli_bench

        return asyncio.run(run_cli_bench(cfg, cwd=cwd))

    if cmd == "server":
        from localagent.server.manager import ModelServerManager

        async def _serve() -> int:
            mgr = ModelServerManager(cfg)
            await mgr.start()
            print(f"{cfg.app.name} model server running at {cfg.server.base_url} (Ctrl+C to stop)")
            try:
                while True:
                    await asyncio.sleep(3600)
            except (KeyboardInterrupt, asyncio.CancelledError):
                await mgr.stop()
                return 0

        return asyncio.run(_serve())

    if cmd == "pull":
        from localagent.server.hf_pull import pull_model

        out = pull_model(cfg, repo_id=args.repo, filename=args.filename, alias=args.alias)
        print(f"Downloaded: {out}")
        return 0

    if cmd == "web":
        return _run_web(cfg, cwd=cwd, port=getattr(args, "port", None), desktop=getattr(args, "desktop", False))

    # Default: TUI
    from localagent.tui.app import run_tui

    return run_tui(
        cfg=cfg,
        cwd=cwd,
        mode=args.mode or cfg.app.default_mode,
        model=args.model or cfg.models.default_fast,
        auto_approve=args.auto_approve or cfg.app.auto_approve,
    )


def _run_web(cfg, cwd: Path, port: int | None = None, desktop: bool = False) -> int:
    try:
        import uvicorn
    except ImportError:
        print("Web dependencies not installed. Run: uv pip install -e '.[web]'", file=sys.stderr)
        return 1

    from localagent.web.app import create_app

    target_port = port or cfg.server.web_port
    app = create_app(cfg=cfg, initial_cwd=cwd)
    url = f"http://{cfg.server.host}:{target_port}"
    print(f"{cfg.app.name} Web UI running at {url}")

    if desktop:
        import threading

        def _serve() -> None:
            uvicorn.run(app, host=cfg.server.host, port=target_port, log_level="warning")

        t = threading.Thread(target=_serve, daemon=True)
        t.start()
        try:
            import webview  # type: ignore[import-not-found]

            webview.create_window(cfg.app.name, url, width=1360, height=860)
            webview.start()
            return 0
        except ImportError:
            print("pywebview not installed; open the URL above in your browser.")
            t.join()
            return 0

    uvicorn.run(app, host=cfg.server.host, port=target_port, log_level="info")
    return 0


def main_web() -> int:
    return main(["web", *sys.argv[1:]])


def main_bench() -> int:
    return main(["bench", *sys.argv[1:]])


if __name__ == "__main__":
    raise SystemExit(main())
