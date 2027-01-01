import json
from pathlib import Path

from clover_lab.core.hardware import HardwareInfo
from clover_lab.core.models import (
    GenerationReport,
    GenerationSettings,
    ModelFormat,
    ModelRecord,
    ReasoningMode,
    RuntimeSettings,
)
from clover_lab.core.run_history import build_run_record, save_run_record


def test_run_record_round_trip(tmp_path):
    record = build_run_record(
        model=ModelRecord("Qwen Test", Path("model.gguf"), ModelFormat.GGUF, 123),
        backend_id="llama_cpp",
        backend_name="llama.cpp",
        backend_version="b9999",
        runtime=RuntimeSettings(reasoning=ReasoningMode.ON),
        generation=GenerationSettings(seed=42),
        system_prompt="sys",
        prompt="hello",
        response="world",
        reasoning="thinking",
        report=GenerationReport(predicted_tokens_per_second=55.5),
        hardware=HardwareInfo("TestOS", "TestCPU", 8, 32.0, []),
    )
    path = save_run_record(record, tmp_path)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["runtime"]["reasoning"] == "on"
    assert loaded["output"]["response"] == "world"
    assert loaded["report"]["predicted_tokens_per_second"] == 55.5
