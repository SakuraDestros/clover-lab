from clover_lab.core.metrics import llama_summary, parse_prometheus


def test_parse_prometheus_and_summary():
    raw = """
# HELP whatever demo
llamacpp:prompt_tokens_seconds 123.5
llamacpp:predicted_tokens_seconds 76.25
llamacpp:requests_processing 1
ignored_metric{slot=\"0\"} 2
ignored_metric{slot=\"1\"} 3
"""
    parsed = parse_prometheus(raw)
    assert parsed["llamacpp:prompt_tokens_seconds"] == 123.5
    assert parsed["ignored_metric"] == 5
    summary = llama_summary(parsed)
    assert summary["llamacpp:predicted_tokens_seconds"] == 76.25
    assert "ignored_metric" not in summary
