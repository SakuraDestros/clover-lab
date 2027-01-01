from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .models import ModelFormat, ModelRecord
from .gguf_metadata import read_metadata


def _safe_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


def _architecture(config: dict) -> str | None:
    architectures = config.get("architectures")
    if isinstance(architectures, list) and architectures:
        return str(architectures[0])
    model_type = config.get("model_type")
    return str(model_type) if model_type else None


def gguf_record(name, path, size, shards=1):
    meta=read_metadata(path)
    arch=meta.get('general.architecture')
    return ModelRecord(name,path,ModelFormat.GGUF,size,architecture=arch if isinstance(arch,str) else None,
                       context_length=meta.get(f'{arch}.context_length'),metadata={'shards':shards})


def scan_models(root: str | Path) -> list[ModelRecord]:
    root = Path(root).expanduser().resolve()
    if not root.exists():
        return []

    found: list[ModelRecord] = []
    seen_hf_dirs: set[Path] = set()

    for current, dirs, files in os.walk(root):
        here = Path(current)
        file_set = set(files)

        groups: dict[tuple[str, int], dict[int, Path]] = {}
        for filename in files:
            if not filename.lower().endswith(".gguf"):
                continue
            path = here / filename
            # External tables/draft models are auxiliaries, not chat checkpoints.
            if re.search(r"(?:^|[-_.])(engram|mtp|mmproj)(?:[-_.]|$)", filename, re.I):
                continue
            match = re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})\.gguf", filename, re.I)
            if match:
                name, index, total = match.groups()
                groups.setdefault((name, int(total)), {})[int(index)] = path
                continue
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            found.append(gguf_record(path.stem, path, size))
        for (name, total), parts in groups.items():
            if total < 1 or set(parts) != set(range(1, total + 1)):
                continue  # Never offer an incomplete split for loading.
            try:
                size = sum(p.stat().st_size for p in parts.values())
            except OSError:
                continue
            found.append(gguf_record(name, parts[1], size, total))

        safetensors = [here / f for f in files if f.lower().endswith(".safetensors")]
        if "config.json" in file_set and safetensors and here not in seen_hf_dirs:
            config = _safe_json(here / "config.json")
            size = 0
            for item in safetensors:
                try:
                    size += item.stat().st_size
                except OSError:
                    pass
            found.append(
                ModelRecord(
                    name=here.name,
                    path=here,
                    format=ModelFormat.SAFETENSORS,
                    size_bytes=size,
                    architecture=_architecture(config),
                    context_length=config.get("max_position_embeddings"),
                    metadata={"config": config},
                )
            )
            seen_hf_dirs.add(here)

    return sorted(found, key=lambda m: (m.name.lower(), str(m.path).lower()))
