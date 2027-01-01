from __future__ import annotations

import json
import platform
import socket
import sys
import zipfile
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any, Iterable

from clover_lab import __version__
from clover_lab.core.hardware import probe_hardware
from clover_lab.core.telemetry import sample_nvidia


def port_is_available(host: str, port: int) -> bool:
    """Return True when Clover can bind the requested local TCP endpoint."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _safe_dataclass(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    return value


def package_versions(names: Iterable[str] = ("PySide6-Essentials", "PySide6", "psutil")) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for name in names:
        try:
            result[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            result[name] = None
    return result


def build_diagnostic_report(backends: Iterable[Any] = ()) -> dict[str, Any]:
    hardware = probe_hardware()
    backend_rows = []
    for backend in backends:
        try:
            probe = backend.probe()
            backend_rows.append({"id": backend.id, **asdict(probe)})
        except Exception as exc:
            backend_rows.append(
                {
                    "id": getattr(backend, "id", "unknown"),
                    "display_name": getattr(backend, "display_name", type(backend).__name__),
                    "available": False,
                    "detail": f"probe failed: {exc}",
                }
            )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "clover_version": __version__,
        "python": {
            "version": sys.version,
            "executable": sys.executable,
            "implementation": platform.python_implementation(),
        },
        "platform": {
            "platform": platform.platform(),
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "packages": package_versions(),
        "hardware": _safe_dataclass(hardware),
        "nvidia_samples": [_safe_dataclass(row) for row in sample_nvidia()],
        "backends": backend_rows,
    }


def export_support_bundle(
    destination: str | Path,
    *,
    backends: Iterable[Any] = (),
    engine_log: str = "",
    raw_command: str = "",
    runtime_settings: Any = None,
    generation_settings: Any = None,
    selected_model: Any = None,
) -> Path:
    """Create a privacy-conscious troubleshooting bundle.

    Prompt text, generated output and saved run history are intentionally excluded.
    Local paths may still appear in the selected model, raw command and backend probe.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.suffix.lower() != ".zip":
        destination = destination.with_suffix(".zip")

    report = build_diagnostic_report(backends)
    context = {
        "runtime_settings": _safe_dataclass(runtime_settings),
        "generation_settings": _safe_dataclass(generation_settings),
        "selected_model": _safe_dataclass(selected_model),
        "raw_command": raw_command,
        "privacy_note": (
            "Clover support bundles exclude system/user prompts, generated responses and run history by default. "
            "Local filesystem paths can appear in model/backend fields and the raw command."
        ),
    }

    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("diagnostics.json", json.dumps(report, indent=2, default=str))
        archive.writestr("context.json", json.dumps(context, indent=2, default=str))
        archive.writestr("engine.log", engine_log or "(engine log empty)\n")
    return destination
