"""Tandem command construction and validation. These files contain no model weights."""
from dataclasses import replace
import os
from pathlib import Path
import socket
import struct

import pytest
from clover_lab.backends.tandem import LaunchedTandem, PROFILES, TandemLaunch, port_free, check_listener
from clover_lab.core.models import GenerationSettings
from clover_lab.core.planning import plan_request
from clover_lab.core.writing import WritingMode


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tiny(path):
    path.write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 1, 0))
    return path


@pytest.fixture
def launch(tmp_path):
    folder = tmp_path / 'My server & models'
    folder.mkdir()
    exe = folder / 'tandem-server.exe'
    exe.write_text("stub for validation only")
    exe.chmod(0o755)
    model = tiny(folder / 'Qwen4 Test さくら.gguf')
    return TandemLaunch(str(exe), str(model), port=free_port())


def test_qwen4_spec_and_request_compatibility(launch):
    model, runtime, spec = launch.prepare()
    assert spec.argv == [launch.executable, "-m", launch.model, "--alias", "qwen4-standard",
                         "--host", "127.0.0.1", "--port", str(launch.port), "-c", "16384",
                         "-np", "1", "--moe-cache-margin-mib", "4096"]
    assert spec.cwd == str(Path(launch.executable).parent)
    backend = LaunchedTandem(launch)
    assert not backend.external and backend.id == "tandem"
    assert runtime.parallel_slots == 1 and model.name == "qwen4-standard"
    assert backend.health_url(runtime).endswith("/health")
    assert backend.build_launch_spec(model, runtime).argv == spec.argv
    plan = plan_request(backend, model.name, runtime, GenerationSettings(max_tokens=4096, seed=9),
                        '', 'Story', writing=WritingMode.BRIEF)
    assert plan.window == 16384 and plan.payload['seed'] == 9
    assert plan.payload['reasoning_budget_tokens'] == 128
    assert plan.payload['stream_options']['include_usage'] is True
    assert launch.model not in str(launch.summary()) and launch.executable not in str(launch.summary())


@pytest.mark.parametrize('profile', list(PROFILES)[1:])
def test_default_flags_on_other_profiles(launch, profile):
    alias, margin = PROFILES[profile]
    item = replace(launch, profile=profile, alias=alias, margin=margin, window=8192)
    _, _, spec = item.prepare()
    assert '--moe-cache-margin-mib' not in spec.argv and alias in spec.argv
    assert spec.argv[spec.argv.index('-c')+1] == '8192'


@pytest.mark.parametrize("changes", [
    dict(executable=""), dict(executable="other.exe"), dict(model="./demo.gguf"),
    dict(alias=""), dict(alias="--host"), dict(alias="test --port 5555"), dict(alias="two\nlines"),
    dict(profile="unknown"), dict(port=0), dict(port=65536), dict(window=511),
    dict(window=262145), dict(margin=-1), dict(margin=True), dict(margin=200000)
])
def test_invalid_settings(launch, changes):
    with pytest.raises(ValueError):
        replace(launch, **changes).prepare()


def test_refuse_other_programs(launch, tmp_path):
    other = tmp_path/'llama-server.exe'
    other.write_bytes(b"test")
    with pytest.raises(ValueError, match="tandem-server"):
        replace(launch, executable=str(other)).prepare()


@pytest.mark.parametrize('name', ['mmproj-test.gguf','model-mtp.gguf','engram.gguf','a.bin','model-projector.GGUF'])
def test_reject_auxiliary_models(launch, tmp_path, name):
    with pytest.raises(ValueError, match='main GGUF'):
        replace(launch, model=str(tiny(tmp_path/name))).prepare()


def test_split_gguf_validation(launch, tmp_path):
    a = tiny(tmp_path/'model-00001-of-00002.gguf')
    first = replace(launch, model=str(a))
    with pytest.raises(ValueError, match='Missing GGUF part 00002'):
        first.prepare()
    b = tiny(tmp_path/'model-00002-of-00002.gguf')
    model, _, spec = first.prepare()
    assert model.metadata['shards'] == 2 and model.size_bytes == 48
    assert str(a) in spec.argv and str(b) not in spec.argv
    with pytest.raises(ValueError, match='00001'):
        replace(launch, model=str(b)).prepare()
    b.write_bytes(b'incomplete')
    with pytest.raises(ValueError, match='header in part 2'):
        first.prepare()


def test_busy_listener_remains_open():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        s.listen()
        port = s.getsockname()[1]
        assert not port_free(port)
        assert check_listener(os.getpid(), port) is not False
        assert s.getsockname()[1] == port
    assert port_free(port)
