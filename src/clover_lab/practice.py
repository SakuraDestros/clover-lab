"""Temporary, loopback-only stream for trying the real controls without a model."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import json
import time

from .core.correction import QUESTION, NOTE, OLD

MODEL = 'practice-only'


def scripted_answer(messages):
    pairs = sum(m['role'] == 'assistant' for m in messages)
    system = messages[0]['content'] if messages[0]['role'] == 'system' else ''
    if messages[-1]['content'] == QUESTION:
        if not system.endswith(NOTE):
            return ["I don't know. ", "There is no current record."]
        if any(m['role'] == 'assistant' and m['content'] == OLD for m in messages):
            # A deliberate failure to exercise the distinction between input and answer.
            return ["The key is in the ceramic rabbit ", "in locker 47 ", "with a lavender ribbon."]
        return ["Look inside the wooden owl ", "in locker 83. ", "It has a copper bell."]
    return ["Scripted reply. ", f"I received {pairs} prior exchange(s). ",
            "System context was " + ("present." if system else "absent.")]


class Responder(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != '/v1/models':
            return self.send_error(404)
        raw = json.dumps({'data': [{'id': MODEL, 'max_model_len': 131072}]}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != '/v1/chat/completions':
            return self.send_error(404)
        try:
            self.connection.settimeout(5)
            size = int(self.headers['Content-Length'])
            if not 1 <= size <= 5_000_000:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            if body['model'] != MODEL or not body['stream']:
                raise ValueError()
            pieces = scripted_answer(body['messages'])
        except (ValueError, KeyError, IndexError, TypeError, OSError):
            return self.send_error(400)

        def emit(delta, reason=None):
            frame = dict(model=MODEL, choices=[dict(delta=delta, finish_reason=reason)])
            self.wfile.write(b'data: ' + json.dumps(frame).encode() + b'\n\n')
            self.wfile.flush()

        try:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            emit(dict(reasoning_content="Practice timing signal. No model is running."))
            for piece in pieces:
                time.sleep(self.server.delay)
                emit(dict(content=piece))
            time.sleep(self.server.delay)
            emit({}, 'stop')
            self.wfile.write(b'data: [DONE]\n\n')
        except OSError:
            pass


@contextmanager
def rehearsal(delay=.38):
    with TemporaryDirectory(prefix='clover-practice-') as folder, ThreadingHTTPServer(
            ('127.0.0.1', 0), Responder) as server:
        server.delay = delay
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .03}, daemon=True)
        thread.start()
        try:
            yield Path(folder), server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=2)
