from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from clover_lab.core.models import BackendProbe, GenerationSettings, ModelFormat, ModelRecord, RuntimeSettings
from .base import InferenceBackend, LaunchSpec


class LlamaCppBackend(InferenceBackend):
    id = "llama_cpp"
    display_name = "llama.cpp"

    def __init__(self, executable_override: str | None = None) -> None:
        self.executable_override = executable_override
        self._help_cache_key: tuple[str, ...] | None = None
        self._help_cache: str | None = None

    def set_executable_override(self, path: str | None) -> None:
        self.executable_override = path.strip() if path else None
        self._help_cache_key = None
        self._help_cache = None

    def _command_prefix(self) -> list[str] | None:
        override = self.executable_override or os.environ.get("CLOVER_LLAMA_SERVER")
        if override and Path(override).exists():
            return [override]
        server = shutil.which("llama-server") or shutil.which("llama-server.exe")
        if server:
            return [server]
        llama = shutil.which("llama") or shutil.which("llama.exe")
        if llama:
            return [llama, "serve"]
        return None

    def _help_text(self) -> str | None:
        prefix = self._command_prefix()
        if not prefix:
            return None
        key = tuple(prefix)
        if self._help_cache_key == key:
            return self._help_cache
        try:
            proc = subprocess.run(prefix + ["--help"], capture_output=True, text=True, timeout=4)
            text = (proc.stdout or "") + "\n" + (proc.stderr or "")
            text = text.strip()
        except (OSError, subprocess.SubprocessError):
            text = ""
        self._help_cache_key = key
        self._help_cache = text or None
        return self._help_cache

    def _supports(self, flag: str) -> bool:
        help_text = self._help_text()
        # With no installed executable, keep the preview forward-looking. Once an executable
        # is selected, advertise/pass only options its own help says it accepts.
        return True if help_text is None else bool(re.search(r"(?<![\w-])" + re.escape(flag) + r"(?![\w-])", help_text))

    def probe(self) -> BackendProbe:
        prefix = self._command_prefix()
        if not prefix:
            return BackendProbe(False, self.display_name, detail="llama-server/llama not found")
        version = None
        try:
            proc = subprocess.run(prefix + ["--version"], capture_output=True, text=True, timeout=3)
            version = (proc.stdout or proc.stderr).strip().splitlines()[0][:200] if (proc.stdout or proc.stderr) else None
        except (OSError, subprocess.SubprocessError):
            pass
        return BackendProbe(True, self.display_name, executable=prefix[0], version=version)

    def compatible(self, model: ModelRecord) -> bool:
        return model.format is ModelFormat.GGUF

    def build_launch_spec(self, model: ModelRecord, settings: RuntimeSettings) -> LaunchSpec:
        prefix = self._command_prefix()
        if not prefix:
            prefix = ["llama-server.exe" if os.name == "nt" else "llama-server"]

        argv = prefix + ["--model", str(model.path), "--host", settings.host, "--port", str(settings.port)]
        omitted: list[str] = []

        def add(flag: str, value: str | int | None = None) -> None:
            if self._supports(flag):
                argv.append(flag)
                if value is not None:
                    argv.append(str(value))
            else:
                omitted.append(flag)

        add("--ctx-size", settings.context_size)
        add("--threads", settings.threads)
        add("--batch-size", settings.batch_size)
        add("--ubatch-size", settings.ubatch_size)
        add("--n-gpu-layers", settings.gpu_layers)
        add("--flash-attn", settings.flash_attention)
        add("--cache-type-k", settings.cache_type_k)
        add("--cache-type-v", settings.cache_type_v)
        add("--reasoning", settings.reasoning.value)
        add("--reasoning-effort", settings.reasoning_effort)
        add("--metrics")
        add("--no-webui")
        add("--parallel", settings.parallel_slots)
        if settings.cpu_moe:
            add("--cpu-moe")
        elif settings.cpu_moe_layers:
            add("--n-cpu-moe", settings.cpu_moe_layers)
        # New architecture-specific options are opt-in and require confirmed help.
        for flag, value in (("--ple", settings.engram_path), ("--lazy-mode", settings.lazy_mode)):
            if value:
                if self._help_text() and self._supports(flag):
                    add(flag, value)
                else:
                    omitted.append(flag)

        if settings.mtp_draft_tokens:
            if self._help_text() and all(self._supports(f) for f in ("--spec-type", "--spec-draft-n-max")) and "draft-mtp" in self._help_text():
                add("--spec-type", "draft-mtp")
                add("--spec-draft-n-max", settings.mtp_draft_tokens)
            else:
                omitted.append("MTP speculative decoding")
        notes = []
        if omitted:
            notes.append(
                "Selected llama.cpp build does not advertise these optional flags, so Clover omitted them: "
                + ", ".join(omitted)
            )
        return LaunchSpec(argv, notes=notes)

    def build_chat_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        generation: GenerationSettings,
    ) -> dict:
        payload = super().build_chat_payload(system_prompt, user_prompt, generation)
        payload.update(
            {
                "top_k": generation.top_k,
                "min_p": generation.min_p,
                "repeat_penalty": generation.repeat_penalty,
                "seed": generation.seed,
            }
        )
        return payload
