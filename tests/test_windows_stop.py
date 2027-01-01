"""Exercise Stop without relying on cross-thread shutdown or a cooperative server."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
import time

import pytest

from clover_lab.core.http_api import OpenAICompatibleClient

MODEL = "stop-test"
REQUEST = {"model": MODEL}
PREFIX = b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
CLOSE = PREFIX + b"Connection: close\r\n\r\n"
CHUNKED = PREFIX + b"Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n"


def packet(content, finish=None):
    data = dict(model=MODEL, choices=[dict(delta=dict(content=content), finish_reason=finish)])
    return b"data: " + json.dumps(data, ensure_ascii=False).encode() + b"\n\n"


GOOD = packet("leaf 🍀", "stop") + b"data: [DONE]\n\n"
CHUNK = ("%x\r\n" % len(GOOD)).encode() + GOOD + b"\r\n0\r\n\r\n"


class PausingHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        srv = self.server
        try:
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/check":
                srv.requests += 1
                self.connection.sendall(srv.before)
                srv.waiting.set()
                srv.release.wait(5)
                self.connection.sendall(srv.after)
            else:
                self.connection.sendall(CLOSE + GOOD)
        except OSError:
            pass  # The client is allowed to disconnect.


@contextmanager
def paused(before, after=b""):
    with ThreadingHTTPServer(("127.0.0.1", 0), PausingHandler) as srv:
        srv.before, srv.after = before, after
        srv.requests = 0
        srv.waiting, srv.release = threading.Event(), threading.Event()
        loop = threading.Thread(target=srv.serve_forever, args=(.01,), daemon=True)
        loop.start()
        try:
            yield srv, "http://127.0.0.1:%d" % srv.server_port
        finally:
            srv.release.set()
            srv.shutdown()
            loop.join(2)


@pytest.mark.parametrize("phase,before", [
    ("silent", b""),
    ("status", b"HTTP/1.1 2"),
    ("header", PREFIX + b"X-Test: partial"),
    ("body", CLOSE + packet("visible draft")),
    ("event", CLOSE + b'data: {"model":'),
    ("chunk", CHUNKED + b"20\r\ndata: {"),
    ("done", CLOSE + packet("stopped", "stop")),
], ids=["silent", "status", "header", "body", "event", "chunk", "done"])
@pytest.mark.parametrize("method", ["event", "client"])
def test_cancel_while_server_stays_blocked(monkeypatch, phase, before, method):
    client = OpenAICompatibleClient()
    stop = threading.Event()
    results, errors, text = [], [], []
    with paused(before) as (srv, url):
        # Simulate a platform where shutdown in a different thread does not
        # interrupt an already pending read. Do not affect the server side.
        shutdown = socket.socket.shutdown
        def ignore_client_shutdown(sock, how):
            if how == socket.SHUT_RDWR:
                return
            return shutdown(sock, how)
        monkeypatch.setattr(socket.socket, 'shutdown', ignore_client_shutdown)
        def request():
            try:
                results.append(client.stream_chat(url + "/check", REQUEST, on_text=text.append,
                                                  stop_event=stop if method == "event" else None))
            except Exception as exc:
                errors.append(exc)
        worker = threading.Thread(target=request, daemon=True)
        worker.start()
        try:
            assert srv.waiting.wait(2)
            time.sleep(.07)
            if method == "event":
                stop.set()
            else:
                client.cancel_active()
                client.cancel_active()
            worker.join(2)
            assert not worker.is_alive(), phase
            assert not errors, errors
            assert len(results) == 1
            assert results[0].stop_reason == "cancelled"
            assert not results[0].answer_complete
            assert not srv.release.is_set()
            # The first handler is still waiting. Retry immediately on this client.
            answer = []
            retry = client.stream_chat(url + "/retry", REQUEST, on_text=answer.append, timeout=2)
            assert retry.answer_complete and answer == ["leaf 🍀"]
            assert "leaf 🍀" not in text and srv.requests == 1
        finally:
            srv.release.set()
            worker.join(2)


@pytest.mark.parametrize("wire,split", [
    (CLOSE + GOOD, 4),
    (CLOSE + GOOD, len(PREFIX)-3),
    (CLOSE + GOOD, len(CLOSE) + GOOD.index("🍀".encode())+1),
    (CHUNKED + CHUNK, len(CHUNKED)+1),
    (CHUNKED + CHUNK, len(CHUNKED)+18),
], ids=["status", "header", "utf8", "chunk-size", "chunk-body"])
def test_slow_valid_stream_survives_multiple_polls(wire, split):
    with paused(wire[:split], wire[split:]) as (srv, url):
        def resume():
            if srv.waiting.wait(2):
                time.sleep(.24)
                srv.release.set()
        releaser = threading.Thread(target=resume, daemon=True)
        releaser.start()
        text = []
        report = OpenAICompatibleClient().stream_chat(url+"/check", REQUEST, timeout=3, on_text=text.append)
        releaser.join(2)
        assert report.answer_complete and text == ["leaf 🍀"] and srv.requests == 1


def test_real_idle_timeout_is_still_an_error_then_retry():
    with paused(PREFIX) as (srv, url):
        client=OpenAICompatibleClient()
        with pytest.raises(TimeoutError):
            client.stream_chat(url+"/check", REQUEST, timeout=.25)
        assert client.stream_chat(url+"/retry", REQUEST, timeout=2).answer_complete


def test_precancel_never_contacts_server_or_leaks_into_next_request():
    with paused(b"") as (srv, url):
        client = OpenAICompatibleClient()
        stop = threading.Event()
        stop.set()
        report = client.stream_chat(url+"/check", REQUEST, stop_event=stop)
        assert report.stop_reason == "cancelled" and not report.answer_complete
        assert not srv.waiting.is_set() and srv.requests == 0
        client.cancel_active()
        assert client.stream_chat(url+"/retry", REQUEST, timeout=2).answer_complete
