"""Hardware detection and live VRAM / RAM / swap telemetry."""

from __future__ import annotations

import platform
import shutil
import subprocess
from dataclasses import asdict, dataclass
from typing import Any

import psutil


@dataclass
class HardwareInfo:
    os_name: str
    arch: str
    cpu_count: int
    ram_total_gb: float
    ram_available_gb: float
    swap_total_gb: float
    swap_used_gb: float
    backend: str  # cuda | metal | rocm | vulkan | cpu
    gpu_name: str
    vram_total_gb: float
    vram_free_gb: float
    unified_memory: bool = False
    wired_ram_gb: float = 0.0

    @property
    def effective_gpu_memory_gb(self) -> float:
        return self.ram_total_gb * 0.75 if self.unified_memory else self.vram_total_gb

    @property
    def memory_used_fraction(self) -> float:
        if self.unified_memory:
            used = self.ram_total_gb - self.ram_available_gb
            return min(1.0, max(0.0, used / max(self.ram_total_gb, 0.1)))
        if self.vram_total_gb > 0:
            used = self.vram_total_gb - self.vram_free_gb
            return min(1.0, max(0.0, used / self.vram_total_gb))
        used = self.ram_total_gb - self.ram_available_gb
        return min(1.0, max(0.0, used / max(self.ram_total_gb, 0.1)))

    def recommended_tier(self) -> str:
        eff = self.effective_gpu_memory_gb
        if eff >= 20:
            return "large"
        if eff >= 10:
            return "medium"
        return "small"

    def recommended_gpu_layers(self, model_vram_gb: float, default_ngl: int = 99) -> int:
        """Use full offload (-ngl 99) when VRAM fits; otherwise scale conservatively."""
        if self.backend == "cpu":
            return 0
        available = self.effective_gpu_memory_gb
        if available <= 0.5:
            return 0
        # Reserve ~1.0 GB for KV cache and runtime overhead
        usable = max(0.5, available - 1.0)
        if usable >= model_vram_gb:
            return default_ngl
        ratio = max(0.0, min(1.0, usable / max(model_vram_gb, 0.1)))
        return max(1, int(ratio * 32))

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["effective_gpu_memory_gb"] = round(self.effective_gpu_memory_gb, 2)
        d["memory_used_fraction"] = round(self.memory_used_fraction, 3)
        d["recommended_tier"] = self.recommended_tier()
        return d


def _probe_nvidia() -> tuple[str, float, float] | None:
    # Fast path: pynvml if installed
    try:
        import pynvml  # type: ignore[import-not-found]

        pynvml.nvmlInit()
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            name = pynvml.nvmlDeviceGetName(handle)
            if isinstance(name, bytes):
                name = name.decode("utf-8", errors="replace")
            info = pynvml.nvmlDeviceGetMemoryInfo(handle)
            return name, info.total / (1024**3), info.free / (1024**3)
        finally:
            pynvml.nvmlShutdown()
    except Exception:
        pass

    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        out = subprocess.check_output(
            [smi, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        ).strip()
        if not out:
            return None
        first = out.splitlines()[0]
        parts = [p.strip() for p in first.split(",")]
        if len(parts) >= 3:
            return parts[0], float(parts[1]) / 1024.0, float(parts[2]) / 1024.0
    except Exception:
        return None
    return None


def _probe_rocm() -> tuple[str, float, float] | None:
    smi = shutil.which("rocm-smi")
    if not smi:
        return None
    try:
        out = subprocess.check_output(
            [smi, "--showmeminfo", "vram", "--json"],
            stderr=subprocess.DEVNULL,
            timeout=3,
            text=True,
        )
        import json

        data = json.loads(out)
        for card_name, info in data.items():
            total = float(info.get("VRAM Total Memory (B)", 0)) / (1024**3)
            used = float(info.get("VRAM Total Used Memory (B)", 0)) / (1024**3)
            if total > 0:
                return f"AMD ROCm ({card_name})", total, max(0.0, total - used)
    except Exception:
        return None
    return None


def _probe_apple_silicon() -> tuple[str, float, float, float] | None:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return None
    try:
        brand = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
    except Exception:
        brand = "Apple Silicon"
    vm = psutil.virtual_memory()
    wired_gb = getattr(vm, "wired", 0) / (1024**3)
    total_gb = vm.total / (1024**3)
    free_gb = vm.available / (1024**3)
    return brand, total_gb, free_gb, wired_gb


def _probe_vulkan() -> bool:
    return bool(shutil.which("vulkaninfo"))


def probe_hardware() -> HardwareInfo:
    """Auto-detect GPU backend, VRAM/RAM capacity, and swap headroom."""
    vm = psutil.virtual_memory()
    try:
        sw = psutil.swap_memory()
        swap_total_gb = sw.total / (1024**3)
        swap_used_gb = sw.used / (1024**3)
    except (RuntimeError, OSError):
        # Windows PDH performance counters can be disabled in restricted environments
        swap_total_gb = 0.0
        swap_used_gb = 0.0
    os_name = platform.system()
    arch = platform.machine()
    cpu_count = psutil.cpu_count(logical=True) or 4
    ram_total_gb = vm.total / (1024**3)
    ram_available_gb = vm.available / (1024**3)

    apple = _probe_apple_silicon()
    if apple:
        name, total_gb, free_gb, wired_gb = apple
        return HardwareInfo(
            os_name=os_name,
            arch=arch,
            cpu_count=cpu_count,
            ram_total_gb=ram_total_gb,
            ram_available_gb=ram_available_gb,
            swap_total_gb=swap_total_gb,
            swap_used_gb=swap_used_gb,
            backend="metal",
            gpu_name=name,
            vram_total_gb=total_gb * 0.75,
            vram_free_gb=free_gb,
            unified_memory=True,
            wired_ram_gb=wired_gb,
        )

    nv = _probe_nvidia()
    if nv:
        name, total_gb, free_gb = nv
        return HardwareInfo(
            os_name=os_name,
            arch=arch,
            cpu_count=cpu_count,
            ram_total_gb=ram_total_gb,
            ram_available_gb=ram_available_gb,
            swap_total_gb=swap_total_gb,
            swap_used_gb=swap_used_gb,
            backend="cuda",
            gpu_name=name,
            vram_total_gb=total_gb,
            vram_free_gb=free_gb,
        )

    rocm = _probe_rocm()
    if rocm:
        name, total_gb, free_gb = rocm
        return HardwareInfo(
            os_name=os_name,
            arch=arch,
            cpu_count=cpu_count,
            ram_total_gb=ram_total_gb,
            ram_available_gb=ram_available_gb,
            swap_total_gb=swap_total_gb,
            swap_used_gb=swap_used_gb,
            backend="rocm",
            gpu_name=name,
            vram_total_gb=total_gb,
            vram_free_gb=free_gb,
        )

    if _probe_vulkan():
        return HardwareInfo(
            os_name=os_name,
            arch=arch,
            cpu_count=cpu_count,
            ram_total_gb=ram_total_gb,
            ram_available_gb=ram_available_gb,
            swap_total_gb=swap_total_gb,
            swap_used_gb=swap_used_gb,
            backend="vulkan",
            gpu_name="Vulkan GPU",
            vram_total_gb=min(ram_total_gb * 0.5, 8.0),
            vram_free_gb=min(ram_available_gb * 0.5, 6.0),
        )

    return HardwareInfo(
        os_name=os_name,
        arch=arch,
        cpu_count=cpu_count,
        ram_total_gb=ram_total_gb,
        ram_available_gb=ram_available_gb,
        swap_total_gb=swap_total_gb,
        swap_used_gb=swap_used_gb,
        backend="cpu",
        gpu_name="CPU only",
        vram_total_gb=0.0,
        vram_free_gb=0.0,
    )
