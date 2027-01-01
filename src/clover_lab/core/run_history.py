from __future__ import annotations

import json
import os
import platform
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from clover_lab.core.hardware import HardwareInfo
from clover_lab.core.models import GenerationReport, GenerationSettings, ModelRecord, RuntimeSettings
from clover_lab.core.telemetry import NvidiaSample


def clover_data_dir() -> Path:
    # The candidate has its own settings, chats, presets and run history.
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "CloverLab-0.0.6"
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / "CloverLab-0.0.6"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "clover-lab-0.0.6"


def _runtime_dict(settings: RuntimeSettings) -> dict[str, Any]:
    data = asdict(settings)
    data["reasoning"] = settings.reasoning.value
    return data


def build_run_record(
    *,
    model: ModelRecord,
    backend_id: str,
    backend_name: str,
    backend_version: str | None,
    runtime: RuntimeSettings,
    generation: GenerationSettings,
    system_prompt: str,
    prompt: str,
    response: str,
    reasoning: str,
    report: GenerationReport,
    hardware: HardwareInfo,
    gpu_samples: list[NvidiaSample] | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "schema_version": 1,
        "created_utc": now.isoformat(),
        "model": {
            "name": model.name,
            "path": str(model.path),
            "format": model.format.value,
            "size_bytes": model.size_bytes,
            "architecture": model.architecture,
            "context_length": model.context_length,
        },
        "backend": {
            "id": backend_id,
            "name": backend_name,
            "version": backend_version,
        },
        "runtime": _runtime_dict(runtime),
        "generation": asdict(generation),
        "input": {
            "system_prompt": system_prompt,
            "prompt": prompt,
        },
        "output": {
            "reasoning": reasoning,
            "response": response,
        },
        "report": asdict(report),
        "hardware": {
            "os_name": hardware.os_name,
            "cpu": hardware.cpu,
            "logical_cpus": hardware.logical_cpus,
            "ram_total_gib": hardware.ram_total_gib,
            "gpus": [asdict(item) for item in hardware.gpus],
        },
        "gpu_samples": [asdict(item) for item in (gpu_samples or [])],
    }


def save_run_record(record: dict[str, Any], directory: str | Path | None = None) -> Path:
    root = Path(directory) if directory else clover_data_dir() / "runs"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    model_name = str(record.get("model", {}).get("name") or "model")
    safe_name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in model_name)[:60].strip("._") or "model"
    backend_id = str(record.get("backend", {}).get("id") or "backend")
    path = root / f"{stamp}_{safe_name}_{backend_id}.json"
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def comparison_text(path: str | Path) -> str:
    """Read a bounded local JSON record, tolerating older schemas and missing metrics."""
    with Path(path).open('rb') as f: raw=f.read(16*1024*1024+1)
    if len(raw)>16*1024*1024: raise ValueError('Run exceeds 16 MiB comparison limit')
    r=json.loads(raw)
    if isinstance(r, dict) and r.get('suite') == 'clover-correction-1':
        rows = r.get('results')
        if not isinstance(rows, list) or len(rows) != 3:
            raise ValueError("Incomplete correction test")
        lines = [f"Model: {rows[0]['request']['model']}", f"Correction test   /   {r['backend']}   /   {r['session_tokens']:,} session tokens",
                 str(r.get('started_utc', '')), "Review answers for meaning. No automatic score."]
        for index, row in enumerate(rows, 1):
            lines.extend(['', f"{index}. {row['case']}", row['answer'], *timing_lines(row['report'])])
        lines.extend(['', 'Requests', json.dumps([x['request'] for x in rows], ensure_ascii=False, indent=2)])
        return '\n'.join(lines)
    if not isinstance(r,dict) or r.get('schema_version') != 1: raise ValueError('Unknown run record')
    model, backend, report = (r.get(k) or {} for k in ('model','backend','report'))
    gen, runtime, output, inp = (r.get(k) or {} for k in ('generation','runtime','output','input'))
    lines = [f"Model: {model.get('name','unknown')}", f"Backend: {backend.get('name','unknown')}",
             f"Writing requested: {r.get('writing_mode', 'Default')}",
             *timing_lines(report), '', 'Runtime:', json.dumps(runtime,indent=2),
             'Sampling:', json.dumps(gen,indent=2), '', 'System as entered:', str(inp.get('system_prompt','')),
             '', 'Prompt:', str(inp.get('prompt','')), '', 'Response:', str(output.get('response',''))]
    if r.get("writing_mode", "Default") != "Default":
        lines.extend(["", "Messages sent:", json.dumps(inp.get("messages", []), ensure_ascii=False, indent=2)])
    return '\n'.join(lines)


def timing_lines(report):
    def number(key, suffix):
        value = report.get(key)
        return f"{value:.3f} {suffix}" if type(value) in (float, int) else "unavailable"
    estimated = ' (client estimate)' if report.get('speed_estimated') else ''
    thinking = report.get('reasoning_tokens')
    first = report.get('ttft_seconds')
    answer = report.get('first_answer_seconds')
    wait = f"{answer - first:.3f} s" if type(answer) in (int, float) and type(first) in (int, float) and answer >= first else "unavailable"
    return [
        f"First token, including reasoning: {number('ttft_seconds', 's')}",
        f"First answer text: {number('first_answer_seconds', 's')}",
        f"First token to first answer text: {wait}",
        f"Thinking tokens: {thinking if type(thinking) is int else 'not reported'}",
        f"Wall time: {number('wall_seconds', 's')}",
        f"Prompt: {number('prompt_tokens_per_second', 'tok/s')}",
        f"Decode: {number('predicted_tokens_per_second', 'tok/s')}{estimated}",
        f"Prompt tokens: {report.get('prompt_tokens')}    Output: {report.get('completion_tokens')}",
        f"Finish: {report.get('stop_reason')}",
    ]
