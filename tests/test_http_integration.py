import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from clover_lab.core.http_api import OpenAICompatibleClient


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({"status": "ok"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        json.loads(self.rfile.read(length) or b"{}")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        events = [
            {
                "id": "chatcmpl-test",
                "choices": [{"delta": {"reasoning_content": "hmm "}, "finish_reason": None}],
            },
            {
                "id": "chatcmpl-test",
                "choices": [{"delta": {"content": "hello"}, "finish_reason": None}],
            },
            {
                "id": "chatcmpl-test",
                "choices": [{"delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
                "timings": {"prompt_per_second": 100.0, "predicted_per_second": 50.0},
            },
        ]
        for event in events:
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def test_real_local_http_health_and_stream():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    client = OpenAICompatibleClient()
    try:
        health = client.health(f"http://{host}:{port}/health", timeout=1)
        assert health.http_status == 200
        assert health.state == "ok"

        text = []
        reasoning = []
        report = client.stream_chat(
            f"http://{host}:{port}/v1/chat/completions",
            {"messages": [{"role": "user", "content": "hi"}], "stream": True},
            on_text=text.append,
            on_reasoning=reasoning.append,
            timeout=2,
        )
        assert "".join(text) == "hello"
        assert "".join(reasoning) == "hmm "
        assert report.request_id == "chatcmpl-test"
        assert report.completion_tokens == 1
        assert report.predicted_tokens_per_second == 50.0
        assert report.stop_reason == "stop"
    finally:
        server.shutdown()
        server.server_close()
