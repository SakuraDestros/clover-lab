from pathlib import Path

from clover_lab.backends.llama_cpp import LlamaCppBackend
from clover_lab.core.models import GenerationSettings


def test_llama_chat_payload_contains_normalized_generation_controls():
    payload = LlamaCppBackend().build_chat_payload(
        "Be concise.",
        "Hello",
        GenerationSettings(max_tokens=99, temperature=0.2, top_p=0.8, top_k=17, min_p=0.1, repeat_penalty=1.2, seed=42),
    )
    assert payload["stream"] is True
    assert payload["max_tokens"] == 99
    assert payload["top_k"] == 17
    assert payload["min_p"] == 0.1
    assert payload["repeat_penalty"] == 1.2
    assert payload["seed"] == 42
    assert payload["messages"] == [
        {"role": "system", "content": "Be concise."},
        {"role": "user", "content": "Hello"},
    ]
