from __future__ import annotations

import re

_METRIC_RE = re.compile(r"^([^\s{]+)(?:\{[^}]*\})?\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)$")


def parse_prometheus(text: str) -> dict[str, float]:
    """Parse unlabeled/simple Prometheus samples into a convenient name -> value map.

    If the same metric appears more than once because of labels, values are summed. Clover
    keeps the raw text available too; this function is only for the compact dashboard.
    """
    result: dict[str, float] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_RE.match(line)
        if not match:
            continue
        name, value = match.groups()
        try:
            number = float(value)
        except ValueError:
            continue
        result[name] = result.get(name, 0.0) + number
    return result


def llama_summary(metrics: dict[str, float]) -> dict[str, float]:
    keys = (
        "llamacpp:prompt_tokens_seconds",
        "llamacpp:predicted_tokens_seconds",
        "llamacpp:prompt_tokens_total",
        "llamacpp:tokens_predicted_total",
        "llamacpp:requests_processing",
        "llamacpp:requests_deferred",
        "llamacpp:n_tokens_max",
    )
    return {key: metrics[key] for key in keys if key in metrics}
