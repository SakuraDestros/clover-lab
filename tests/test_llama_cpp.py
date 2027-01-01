from pathlib import Path

from clover_lab.backends.llama_cpp import LlamaCppBackend
from clover_lab.core.models import ModelFormat, ModelRecord, ReasoningMode, RuntimeSettings


def test_llama_command_contains_normalized_controls(monkeypatch):
    monkeypatch.delenv("CLOVER_LLAMA_SERVER", raising=False)
    backend = LlamaCppBackend()
    monkeypatch.setattr(backend, "_command_prefix", lambda: ["llama-server"])
    model = ModelRecord("test", Path("model.gguf"), ModelFormat.GGUF, 1)
    settings = RuntimeSettings(
        context_size=16384,
        gpu_layers="all",
        flash_attention="on",
        cache_type_k="q8_0",
        cache_type_v="q8_0",
        cpu_moe=True,
        reasoning=ReasoningMode.ON,
        reasoning_effort="high",
    )
    argv = backend.build_launch_spec(model, settings).argv
    text = " ".join(argv)
    assert "--ctx-size 16384" in text
    assert "--n-gpu-layers all" in text
    assert "--flash-attn on" in text
    assert "--cache-type-k q8_0" in text
    assert "--cpu-moe" in argv
    assert "--reasoning on" in text
    assert "--reasoning-effort high" in text


def test_llama_command_omits_flags_not_supported_by_selected_build(monkeypatch):
    backend = LlamaCppBackend()
    monkeypatch.setattr(backend, "_command_prefix", lambda: ["llama-server"])
    monkeypatch.setattr(
        backend,
        "_help_text",
        lambda: "--model --host --port --ctx-size --threads --batch-size --ubatch-size --n-gpu-layers --metrics",
    )
    model = ModelRecord("test", Path("model.gguf"), ModelFormat.GGUF, 1)
    settings = RuntimeSettings(reasoning=ReasoningMode.ON, reasoning_effort="high", flash_attention="on")
    spec = backend.build_launch_spec(model, settings)
    assert "--metrics" in spec.argv
    assert "--reasoning" not in spec.argv
    assert "--flash-attn" not in spec.argv
    assert spec.notes and "--reasoning" in spec.notes[0]
