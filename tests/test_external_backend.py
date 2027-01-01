import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from clover_lab.backends.external import ExternalBackend, StrataBackend
from clover_lab.backends.registry import built_in_backends
from clover_lab.core.models import RuntimeSettings, GenerationSettings
from clover_lab.core.http_api import OpenAICompatibleClient

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def send_json(self, status, data):
        body=json.dumps(data).encode(); self.send_response(status); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path=='/redirect':
            self.send_response(302); self.send_header('Location','http://example.com'); self.end_headers(); return
        if self.headers.get('Authorization')!='Bearer test-key': self.send_json(401,{}); return
        self.send_json(200, {'data':[{'id':'Qwen4','max_model_len':8192},{'id':'other'},{'id':'Qwen4'}]})
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.headers.get('Authorization')!='Bearer test-key' or data.get('model')!='Qwen4': self.send_json(401,{}); return
        self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.end_headers()
        def emit(event): self.wfile.write(('data: '+json.dumps(event)+'\n\n').encode()); self.wfile.flush()
        emit({'choices':[{'delta':{'reasoning_content':'think'}}]}); time.sleep(.02)
        if self.path.endswith('/error'):
            emit({'error':{'message':'bad request'}}); return
        if self.path.endswith('/truncated'): return
        emit({'choices':[{'delta':{'content':'answer'},'finish_reason':'stop'}]})
        emit({'choices':[],'usage':{'completion_tokens':6,'prompt_tokens':3}})
        self.wfile.write(b'data: [DONE]\n\n')

@pytest.fixture
def server():
    s=ThreadingHTTPServer(('127.0.0.1',0),Handler); t=threading.Thread(target=s.serve_forever,daemon=True); t.start()
    yield s.server_address[1]
    s.shutdown(); s.server_close(); t.join(timeout=2)

def test_registry_and_payloads():
    assert [b.id for b in built_in_backends()]==['llama_cpp','strata','tandem','external']
    gen=GenerationSettings(top_k=42,seed=2)
    a=ExternalBackend(); b=StrataBackend()
    assert a.health_url(RuntimeSettings(port=8123))=='http://127.0.0.1:8123/v1/models'
    assert 'top_k' not in a.build_chat_payload('','hi',gen)
    assert b.build_chat_payload('','hi',gen)['top_k']==42
    with pytest.raises(RuntimeError): b.build_launch_spec(None,RuntimeSettings())

def test_authenticated_model_discovery_and_stream(server):
    url=f'http://127.0.0.1:{server}'
    client=OpenAICompatibleClient('test-key')
    assert client.model_ids(url+'/v1/models')==['Qwen4','other']
    assert client.model_rows(url+'/v1/models')[0]['max_model_len']==8192
    with pytest.raises(Exception): OpenAICompatibleClient().model_ids(url+'/v1/models')
    text=[]; reasoning=[]
    report=client.stream_chat(url+'/v1/chat/completions',{'model':'Qwen4'},on_text=text.append,on_reasoning=reasoning.append,timeout=2)
    assert text==['answer'] and reasoning==['think'] and report.stop_reason=='stop'
    assert report.speed_estimated and report.predicted_tokens_per_second>0
    assert report.completion_tokens==6

@pytest.mark.parametrize('path', ['/error','/truncated'])
def test_invalid_stream_is_not_success(server,path):
    with pytest.raises(RuntimeError): OpenAICompatibleClient('test-key').stream_chat(f'http://127.0.0.1:{server}'+path,{'model':'Qwen4'},timeout=2)

def test_reject_remote_and_redirect(server):
    client=OpenAICompatibleClient('test-key')
    with pytest.raises(ValueError): client.model_ids('http://example.com/v1/models')
    with pytest.raises(Exception): client.model_ids(f'http://127.0.0.1:{server}/redirect')
