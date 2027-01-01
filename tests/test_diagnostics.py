from __future__ import annotations

import json
import socket
import zipfile
from pathlib import Path

from clover_lab.core.diagnostics import export_support_bundle, port_is_available
from clover_lab.core.models import GenerationSettings, RuntimeSettings


def test_port_check_detects_bound_port() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        assert not port_is_available("127.0.0.1", port)
    assert port_is_available("127.0.0.1", port)


def test_support_bundle_excludes_prompt_content(tmp_path: Path) -> None:
    out = export_support_bundle(
        tmp_path / "support",
        runtime_settings=RuntimeSettings(port=9999),
        generation_settings=GenerationSettings(seed=123),
        engine_log="engine says hello",
        raw_command="llama-server --model C:/models/test.gguf",
    )
    assert out.exists()
    with zipfile.ZipFile(out) as archive:
        names = set(archive.namelist())
        assert names == {"diagnostics.json", "context.json", "engine.log"}
        context = json.loads(archive.read("context.json"))
        assert context["runtime_settings"]["port"] == 9999
        assert context["generation_settings"]["seed"] == 123
        assert "system_prompt" not in context
        assert "user_prompt" not in context
        assert "response" not in context
        assert "reasoning" not in context
        assert archive.read("engine.log").decode() == "engine says hello"
