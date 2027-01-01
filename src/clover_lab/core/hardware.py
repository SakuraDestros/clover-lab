from __future__ import annotations

import os
import platform
import shutil
import subprocess
from dataclasses import dataclass, field

try:
    import psutil
except ImportError:  # optional during source inspection/tests
    psutil = None


@dataclass(slots=True)
class GPUInfo:
    name: str
    memory_total_mib: int | None = None
    memory_free_mib: int | None = None
    driver: str | None = None


@dataclass(slots=True)
class HardwareInfo:
    os_name: str
    cpu: str
    logical_cpus: int | None
    ram_total_gib: float | None
    gpus: list[GPUInfo] = field(default_factory=list)


def _nvidia_gpus() -> list[GPUInfo]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    cmd = [exe, "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"]
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return []
    result: list[GPUInfo] = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 4:
            try:
                total = int(parts[1])
                free = int(parts[2])
            except ValueError:
                total = free = None
            result.append(GPUInfo(parts[0], total, free, parts[3]))
    return result


def probe_hardware() -> HardwareInfo:
    ram = None
    if psutil is not None:
        try:
            ram = psutil.virtual_memory().total / (1024 ** 3)
        except Exception:
            ram = None
    cpu = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER") or "Unknown CPU"
    return HardwareInfo(
        os_name=f"{platform.system()} {platform.release()}",
        cpu=cpu,
        logical_cpus=os.cpu_count(),
        ram_total_gib=ram,
        gpus=_nvidia_gpus(),
    )
