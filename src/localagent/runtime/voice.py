"""Offline-first voice interface helper (Windows SAPI / macOS say / espeak TTS + optional Whisper STT check)."""

from __future__ import annotations

import asyncio
import platform
import shutil


def voice_capabilities() -> dict[str, bool]:
    sys_name = platform.system()
    tts = (sys_name in {"Windows", "Darwin"}) or bool(shutil.which("espeak")) or bool(shutil.which("espeak-ng"))
    try:
        import faster_whisper  # noqa: F401

        stt = True
    except ImportError:
        stt = False
    return {"tts_available": tts, "stt_available": stt}


async def speak_text(text: str) -> bool:
    """Speak short status text locally using OS built-in TTS (zero cloud)."""
    clean = " ".join(text.replace('"', "").replace("'", "").split())[:280]
    if not clean:
        return False
    sys_name = platform.system()
    if sys_name == "Windows":
        ps = f'Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak("{clean}")'
        proc = await asyncio.create_subprocess_exec("powershell", "-NoProfile", "-Command", ps, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        await proc.wait()
        return proc.returncode == 0
    if sys_name == "Darwin":
        proc = await asyncio.create_subprocess_exec("say", clean)
        await proc.wait()
        return proc.returncode == 0
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if espeak:
        proc = await asyncio.create_subprocess_exec(espeak, clean)
        await proc.wait()
        return proc.returncode == 0
    return False
