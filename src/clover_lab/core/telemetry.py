from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(slots=True)
class NvidiaSample:
    index: int
    utilization_gpu_percent: float | None
    memory_used_mib: float | None
    memory_total_mib: float | None
    power_draw_watts: float | None


def sample_nvidia() -> list[NvidiaSample]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    fields = "index,utilization.gpu,memory.used,memory.total,power.draw"
    cmd = [exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"]
    try:
        output = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return []

    def number(value: str) -> float | None:
        try:
            return float(value.strip())
        except ValueError:
            return None

    samples: list[NvidiaSample] = []
    for line in output.splitlines():
        parts = [item.strip() for item in line.split(",")]
        if len(parts) != 5:
            continue
        try:
            index = int(parts[0])
        except ValueError:
            continue
        samples.append(NvidiaSample(index, number(parts[1]), number(parts[2]), number(parts[3]), number(parts[4])))
    return samples
