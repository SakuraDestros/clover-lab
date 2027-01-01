import struct
from clover_lab.core.gguf_metadata import read_metadata
from clover_lab.core.model_scanner import scan_models

def string(s):
    b=s.encode(); return struct.pack('<Q',len(b))+b

def test_metadata_read_and_split(tmp_path):
    header=b'GGUF'+struct.pack('<IQQ',3,0,3)
    header+=string('general.architecture')+struct.pack('<I',8)+string('qwen4')
    header+=string('tokenizer.ggml.tokens')+struct.pack('<IIQ',9,8,2)+string('hello')+string('world')
    header+=string('qwen4.context_length')+struct.pack('<II',4,1048576)
    p=tmp_path/'model-00001-of-00002.gguf'; p.write_bytes(header)
    (tmp_path/'model-00002-of-00002.gguf').write_bytes(b'x')
    model=scan_models(tmp_path)[0]
    assert model.architecture=='qwen4' and model.context_length==1048576 and model.metadata['shards']==2
    p.write_bytes(header[:14]); assert read_metadata(p)=={}
