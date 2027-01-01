from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from clover_lab.core.models import BackendProbe, GenerationSettings, ModelRecord, RuntimeSettings


@dataclass(slots=True)
class LaunchSpec:
    argv: list[str]
    cwd: str | None = None
    notes: list[str] | None = None

    def pretty(self) -> str:
        import subprocess
        return subprocess.list2cmdline(self.argv)


class InferenceBackend(ABC):
    external = False
    default_port = 8080
    default_window = 8192
    id: str
    display_name: str

    @abstractmethod
    def probe(self) -> BackendProbe:
        raise NotImplementedError

    @abstractmethod
    def compatible(self, model: ModelRecord) -> bool:
        raise NotImplementedError

    @abstractmethod
    def build_launch_spec(self, model: ModelRecord, settings: RuntimeSettings) -> LaunchSpec:
        raise NotImplementedError

    def base_url(self, settings: RuntimeSettings) -> str:
        return f"http://{settings.host}:{settings.port}"

    def health_url(self, settings: RuntimeSettings) -> str:
        return f"{self.base_url(settings)}/health"

    def chat_url(self, settings: RuntimeSettings) -> str:
        return f"{self.base_url(settings)}/v1/chat/completions"

    def metrics_url(self, settings: RuntimeSettings) -> str:
        return f"{self.base_url(settings)}/metrics"

    def build_chat_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        generation: GenerationSettings,
    ) -> dict:
        messages: list[dict[str, str]] = []
        if system_prompt.strip():
            messages.append({"role": "system", "content": system_prompt.strip()})
        messages.append({"role": "user", "content": user_prompt})
        return {
            "model": "clover-local",
            "messages": messages,
            "stream": True,
            "max_tokens": generation.max_tokens,
            "temperature": generation.temperature,
            "top_p": generation.top_p,
        }
