"""Local media/ storage, sidecar metadata JSON, and gallery listing."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


def file_sha256_short(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()[:16]


def make_output_path(media_dir: Path, prefix: str = "gen", ext: str = "png", index: int = 0) -> Path:
    media_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    suffix = f"_{index}" if index > 0 else ""
    base = media_dir / f"{prefix}_{ts}{suffix}.{ext.lstrip('.')}"
    n = 1
    while base.exists():
        base = media_dir / f"{prefix}_{ts}{suffix}_{n}.{ext.lstrip('.')}"
        n += 1
    return base


def write_sidecar(image_path: Path, metadata: dict[str, Any]) -> Path:
    meta = {
        **metadata,
        "path": str(image_path),
        "filename": image_path.name,
        "created_at": time.time(),
    }
    sidecar = image_path.with_suffix(".json")
    sidecar.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return sidecar


def list_gallery(media_dir: Path, limit: int = 60) -> list[dict[str, Any]]:
    if not media_dir.exists():
        return []
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    images = [p for p in media_dir.iterdir() if p.is_file() and p.suffix.lower() in exts]
    images.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[dict[str, Any]] = []
    for img in images[:limit]:
        sidecar = img.with_suffix(".json")
        meta: dict[str, Any] = {}
        if sidecar.is_file():
            try:
                meta = json.loads(sidecar.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        st = img.stat()
        out.append(
            {
                "filename": img.name,
                "path": str(img),
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
                **meta,
            }
        )
    return out


def validate_input_image(path: str | Path) -> Path:
    raw = str(path).strip().strip('"').strip("'")
    # Repair pasted Windows paths missing leading drive letter (e.g. ":\Users\...")
    if raw.startswith(":\\") or raw.startswith(":/"):
        raw = "C" + raw
    p = Path(raw).expanduser()
    if not p.is_file():
        # If user omitted extension (e.g. "my_photo"), try common image extensions
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            for ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                cand = Path(str(p) + ext)
                if cand.is_file():
                    return cand.resolve()
        # Glob fallback in same directory (handles slight spacing/extension omission)
        if p.parent.is_dir():
            matches = [
                m for m in p.parent.glob(f"{p.name}*")
                if m.is_file() and m.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
            ]
            if len(matches) == 1:
                return matches[0].resolve()
        raise FileNotFoundError(f"Input image not found: {path}")
    resolved = p.resolve()
    if resolved.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
        raise ValueError(f"Unsupported image format '{resolved.suffix}'. Use PNG, JPG, WebP, or BMP.")
    return resolved


def copy_to_output_dest(src_path: Path, out_dest: str | Path) -> Path:
    """Save/copy a verified image to a user-specified file path or folder (creating folders if needed)."""
    import shutil

    raw = str(out_dest).strip().strip('"').strip("'")
    dest = Path(raw).expanduser().resolve()
    # Treat as directory if it exists as a dir or has no image extension
    if dest.is_dir() or dest.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        dest.mkdir(parents=True, exist_ok=True)
        dest = dest / src_path.name
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)

    if dest.suffix.lower() in {".jpg", ".jpeg"} and src_path.suffix.lower() == ".png":
        from PIL import Image

        Image.open(src_path).convert("RGB").save(dest, format="JPEG", quality=95)
    else:
        shutil.copy2(str(src_path), str(dest))

    if not dest.exists() or dest.stat().st_size == 0:
        raise RuntimeError(f"Failed to write output image to: {dest}")
    return dest
