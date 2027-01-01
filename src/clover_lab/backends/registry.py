from __future__ import annotations

from .base import InferenceBackend
from .llama_cpp import LlamaCppBackend
from .external import ExternalBackend, StrataBackend, TandemBackend


def built_in_backends() -> list[InferenceBackend]:
    return [LlamaCppBackend(), StrataBackend(), TandemBackend(), ExternalBackend()]
