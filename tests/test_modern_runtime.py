from pathlib import Path
from clover_lab.core.model_scanner import scan_models
from clover_lab.backends.llama_cpp import LlamaCppBackend
from clover_lab.core.models import ModelRecord,ModelFormat,RuntimeSettings

def test_split_and_auxiliary_detection(tmp_path):
    for name in ['Qwen-00001-of-00002.gguf','Qwen-00002-of-00002.gguf','Broken-00001-of-00002.gguf','Qwen-engram-Q8.gguf','Qwen-mtp.gguf','mmproj.gguf','normal.gguf']:
        (tmp_path/name).write_bytes(b'abc')
    models=scan_models(tmp_path)
    assert {m.name for m in models}=={'Qwen','normal'}
    q=next(m for m in models if m.name=='Qwen')
    assert q.size_bytes==6 and q.metadata['shards']==2 and '00001' in q.path.name

def test_new_runtime_options(monkeypatch):
    b=LlamaCppBackend(); monkeypatch.setattr(b,'_command_prefix',lambda:['llama-server'])
    monkeypatch.setattr(b,'_help_text',lambda:'--parallel --n-cpu-moe --ple --lazy-mode --spec-type draft-mtp --spec-draft-n-max')
    m=ModelRecord('q',Path('q.gguf'),ModelFormat.GGUF,1)
    s=RuntimeSettings(cpu_moe_layers=12,engram_path='table.gguf',lazy_mode='auto',mtp_draft_tokens=3)
    argv=b.build_launch_spec(m,s).argv
    for flag,value in [('--parallel','1'),('--n-cpu-moe','12'),('--ple','table.gguf'),('--lazy-mode','auto'),('--spec-type','draft-mtp'),('--spec-draft-n-max','3')]:
        assert argv[argv.index(flag)+1]==value
    monkeypatch.setattr(b,'_help_text',lambda:'--n-cpu-moe-draft --parallel')
    spec=b.build_launch_spec(m,s)
    assert '--n-cpu-moe' not in spec.argv and '--ple' not in spec.argv and '--spec-type' not in spec.argv
    assert 'MTP' in spec.notes[0]
