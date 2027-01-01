import json
from pathlib import Path

from clover_lab.core.model_scanner import scan_models
from clover_lab.core.models import ModelFormat


def test_scans_gguf_and_safetensors(tmp_path: Path):
    gguf = tmp_path / "tiny-q4.gguf"
    gguf.write_bytes(b"GGUF" + b"0" * 10)

    hf = tmp_path / "my-model"
    hf.mkdir()
    (hf / "config.json").write_text(json.dumps({"model_type": "qwen", "max_position_embeddings": 32768}))
    (hf / "model.safetensors").write_bytes(b"x" * 20)

    models = scan_models(tmp_path)
    assert len(models) == 2
    assert {m.format for m in models} == {ModelFormat.GGUF, ModelFormat.SAFETENSORS}
