from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from clover_lab.core.models import GenerationSettings, ReasoningMode, RuntimeSettings
from clover_lab.core.run_history import clover_data_dir


PRESET_SCHEMA_VERSION = 1


def preset_dir() -> Path:
    return clover_data_dir() / "presets"


def _safe_name(name: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_. " else "_" for ch in name).strip(" ._")
    return safe[:80] or "preset"


def save_preset(name: str, runtime: RuntimeSettings, generation: GenerationSettings, directory: str | Path | None = None) -> Path:
    root = Path(directory) if directory else preset_dir()
    root.mkdir(parents=True, exist_ok=True)
    runtime_data = asdict(runtime)
    runtime_data["reasoning"] = runtime.reasoning.value
    payload = {
        "schema_version": PRESET_SCHEMA_VERSION,
        "name": name.strip() or "Preset",
        "runtime": runtime_data,
        "generation": asdict(generation),
    }
    path = root / f"{_safe_name(payload['name'])}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def list_presets(directory: str | Path | None = None) -> list[tuple[str, Path]]:
    root = Path(directory) if directory else preset_dir()
    if not root.exists():
        return []
    found: list[tuple[str, Path]] = []
    for path in root.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            name = str(payload.get("name") or path.stem)
        except (OSError, json.JSONDecodeError):
            continue
        found.append((name, path))
    return sorted(found, key=lambda item: item[0].lower())


def load_preset(path: str | Path) -> tuple[str, RuntimeSettings, GenerationSettings]:
    payload: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != PRESET_SCHEMA_VERSION:
        raise ValueError("Unsupported Clover preset schema")

    runtime_data = dict(payload.get("runtime") or {})
    if "reasoning" in runtime_data:
        runtime_data["reasoning"] = ReasoningMode(runtime_data["reasoning"])
    generation_data = dict(payload.get("generation") or {})
    runtime = RuntimeSettings(**runtime_data)
    generation = GenerationSettings(**generation_data)
    return str(payload.get("name") or Path(path).stem), runtime, generation
