from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

import pytest
from clover_lab.core.http_api import OpenAICompatibleClient


def packet(delta, reason=None, model="demo", **extra):
    frame = dict(choices=[dict(delta=delta,finish_reason=reason)], **extra)
    if model:
        frame['model'] = model
    return b'data: ' + json.dumps(frame).encode() + b'\n\n'


DONE = b'data: [DONE]\n\n'
END = packet({}, 'stop')
GOOD = packet({'content':'hello'})


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        try:
            if self.path == '/redirect':
                self.send_response(302)
                self.send_header('Location', '/followed')
                self.end_headers()
                return
            if self.path == '/headers':
                self.server.entered.set()
                self.server.release.wait(5)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.end_headers()
            for frame in self.server.frames:
                self.wfile.write(frame)
                self.wfile.flush()
                if self.path == '/body':
                    self.server.entered.set()
                    self.server.release.wait(5)
                if self.path == '/timing':
                    time.sleep(.008)
        except OSError:
            pass


@pytest.fixture
def endpoint():
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        server.entered = threading.Event()
        server.release = threading.Event()
        server.frames = [GOOD, END, DONE]
        thread.start()
        try:
            yield server, f"http://127.0.0.1:{server.server_port}"
        finally:
            server.release.set()
            server.shutdown()
            thread.join(timeout=2)


@pytest.mark.parametrize('bad', [
    [GOOD,END], [GOOD, DONE], [GOOD, END, GOOD, DONE], [END,DONE],
    [GOOD,packet({},'stop',model='wrong'),DONE], [packet({'content':'<think>unfinished'}),END,DONE],
    [packet({'reasoning_content':'thinking'}),END,DONE],
    [packet({'tool_calls':[{}]}),END,DONE], [packet({'role':'user','content':'x'}),END,DONE],
    [packet({'content': ['part']}), END,DONE], [packet({},'content_filter'), DONE],
    [b'data: {\n\n',GOOD,END,DONE], [b'data: '+b'x'*262145+b'\n\n',END,DONE],
    [b'data: {"choices":[{},{}]}\n\n',END,DONE],
])
def test_reject_incomplete_malformed_or_mismatched(endpoint,bad):
    server,url = endpoint
    server.frames = bad
    with pytest.raises(RuntimeError):
        OpenAICompatibleClient().stream_chat(url+'/chat',{'model':'demo'},timeout=2)


def test_two_channels_and_answer_latency(endpoint):
    server,url=endpoint
    server.frames = [packet({'reasoning':'first'}),packet({'content':'<thi'}),
                     packet({'content':'nk>inside</thin'}),packet({'content':'k>hello'}),
                     packet({'content':' < 2'},'stop'), b'data: {"choices":[],"usage":{"completion_tokens":7},'
                     b'"timings":{"prompt_per_second":9.0,"predicted_per_second":30.0}}\n\n', DONE]
    answer,reason=[],[]
    r = OpenAICompatibleClient().stream_chat(url+'/timing',{'model':'demo'},
                                              on_text=answer.append,on_reasoning=reason.append)
    assert r.answer_complete and ''.join(answer)=='hello < 2' and ''.join(reason)=='firstinside'
    assert 0 <= r.ttft_seconds < r.first_answer_seconds <= r.wall_seconds
    assert r.prompt_tokens_per_second == 9 and r.predicted_tokens_per_second == 30
    assert not r.speed_estimated and r.completion_tokens == 7


@pytest.mark.parametrize('frames', [
    [packet({'content':'answer'},'stop',model=None), DONE],
    [packet({'content':'truncated'},'length'), DONE],
    [packet({'content':'draft'},model=None), END, DONE],
])
def test_draft_only(endpoint,frames):
    server,url=endpoint
    server.frames=frames
    r=OpenAICompatibleClient().stream_chat(url+'/chat',{'model':'demo'})
    assert not r.answer_complete


@pytest.mark.parametrize('where',['headers','body'])
def test_stop_during_blocked_reads_then_retry(endpoint,where):
    server,url=endpoint
    client=OpenAICompatibleClient()
    stop=threading.Event()
    result=[]
    def send():
        result.append(client.stream_chat(url+'/'+where,{'model':'demo'},stop_event=stop,timeout=6))
    worker=threading.Thread(target=send,daemon=True)
    worker.start()
    try:
        assert server.entered.wait(2)
        stop.set()
        client.cancel_active()
        worker.join(2)
        assert not worker.is_alive()
        assert result[0].stop_reason=='cancelled' and not result[0].answer_complete
    finally:
        server.release.set()
    assert client.stream_chat(url+'/retry',{'model':'demo'},timeout=2).answer_complete


def test_post_does_not_redirect_or_use_hostnames(endpoint):
    _,url=endpoint
    client=OpenAICompatibleClient()
    with pytest.raises(RuntimeError, match="302"):
        client.stream_chat(url+'/redirect', {})
    for target in ("http://localhost/v1", "http://example.com/x", "http://key@127.0.0.1:1234/chat"):
        with pytest.raises(ValueError):
            client.stream_chat(target,{})


def test_no_invented_rate_from_one_buffered_event(endpoint):
    server,url = endpoint
    server.frames = [packet(dict(content="buffered"), "stop", usage={"completion_tokens":99}),DONE]
    report=OpenAICompatibleClient().stream_chat(url+'/chat',{'model':'demo'})
    assert report.answer_complete and report.predicted_tokens_per_second is None
