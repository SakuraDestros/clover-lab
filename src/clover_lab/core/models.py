from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class ModelFormat(str, Enum):
    GGUF = "GGUF"
    SAFETENSORS = "Safetensors"
    API = "Server model"


class ReasoningMode(str, Enum):
    AUTO = "auto"
    ON = "on"
    OFF = "off"


@dataclass(slots=True)
class ModelRecord:
    name: str
    path: Path
    format: ModelFormat
    size_bytes: int
    architecture: str | None = None
    context_length: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def size_gib(self) -> float:
        return self.size_bytes / (1024 ** 3)


@dataclass(slots=True)
class RuntimeSettings:
    context_size: int = 8192
    threads: int = -1
    batch_size: int = 2048
    ubatch_size: int = 512
    gpu_layers: str = "auto"
    flash_attention: str = "auto"
    cache_type_k: str = "f16"
    cache_type_v: str = "f16"
    cpu_moe: bool = False
    cpu_moe_layers: int = 0
    parallel_slots: int = 1
    engram_path: str = ""
    lazy_mode: str = ""
    mtp_draft_tokens: int = 0
    reasoning: ReasoningMode = ReasoningMode.AUTO
    reasoning_effort: str = "default"
    host: str = "127.0.0.1"
    port: int = 8080


@dataclass(slots=True)
class GenerationSettings:
    max_tokens: int = 512
    temperature: float = 0.7
    top_p: float = 0.95
    top_k: int = 40
    min_p: float = 0.05
    repeat_penalty: float = 1.0
    seed: int = -1


@dataclass(slots=True)
class BackendProbe:
    available: bool
    display_name: str
    executable: str | None = None
    version: str | None = None
    detail: str = ""


@dataclass(slots=True)
class GenerationReport:
    request_id: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    cached_tokens: int | None = None
    prompt_tokens_per_second: float | None = None
    predicted_tokens_per_second: float | None = None
    ttft_seconds: float | None = None
    wall_seconds: float | None = None
    stop_reason: str | None = None
    speed_estimated: bool = False
    response_model: str | None = None
    first_answer_seconds: float | None = None
    answer_complete: bool = False
    reasoning_tokens: int | None = None
