import io
import json

from clover_lab.core.http_api import OpenAICompatibleClient


def test_sse_json_parser_handles_done_and_comments():
    events = [
        {"id": "one", "choices": [{"delta": {"content": "Hi"}}]},
        {"id": "one", "choices": [{"delta": {"content": " there"}}]},
    ]
    blob = (
        ": ping\n\n"
        + "\n\n".join("data: " + json.dumps(item) for item in events)
        + "\n\ndata: [DONE]\n\n"
    ).encode()
    parsed = list(OpenAICompatibleClient._sse_json_lines(io.BytesIO(blob)))
    assert parsed == events
