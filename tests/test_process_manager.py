import sys
import time

from clover_lab.backends.base import LaunchSpec
from clover_lab.core.process_manager import EngineProcess


def test_engine_process_captures_output_and_stops():
    messages = []
    engine = EngineProcess(on_log=messages.append)
    code = "import time; print('clover-child-ready', flush=True); time.sleep(10)"
    engine.start(LaunchSpec([sys.executable, "-u", "-c", code]))
    deadline = time.time() + 3
    while time.time() < deadline and not messages:
        time.sleep(0.02)
    assert any("clover-child-ready" in line for line in messages)
    assert engine.running
    engine.stop(grace_seconds=0.5)
    assert not engine.running
