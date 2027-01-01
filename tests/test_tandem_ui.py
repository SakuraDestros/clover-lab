"""Exercise the GUI and a real child process speaking scripted loopback HTTP."""
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip('PySide6')
from PySide6.QtWidgets import QApplication
from test_workbench import app, normal, attach, choose, wait_until
from test_tandem_launch import launch, free_port, tiny
from clover_lab.backends.base import LaunchSpec
from clover_lab.backends.tandem import PROFILES, port_free
from clover_lab.core.http_api import OpenAICompatibleClient
from clover_lab.core.run_history import comparison_text
from clover_lab.practice import rehearsal
from clover_lab.ui import main_window as ui
from clover_lab.ui.tandem import TandemDialog


STUB = r"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json, sys, time
from pathlib import Path

def arg(k):
    return sys.argv[sys.argv.index(k)+1]

alias = arg("--alias")
if alias == "exit-now":
    print("requested exit", flush=True)
    sys.exit(17)
if alias == "wrong-model":
    alias = "other-id"
assert Path(arg('-m')).exists()
assert arg('--host') == '127.0.0.1' and arg('-np') == '1'
assert arg('--moe-cache-margin-mib') == '4096'
assert arg('-c') == '16384'

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        if self.path == "/health":
            if alias == "still-loading":
                self.send_error(503)
                return
            result = {"status":"ok"}
        elif self.path == "/v1/models":
            result = {"data":[{"id":alias, "max_model_len":1024 if alias == "short-window" else 65536}]}
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/chat/completions"
        assert body["model"] == alias
        assert body["stream"] and body["stream_options"]["include_usage"]
        assert self.headers.get("Authorization") == "Bearer no-key"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        def emit(s, stop):
            obj = dict(model=alias, choices=[dict(delta=dict(content=s),finish_reason=stop)])
            self.wfile.write(b"data: "+json.dumps(obj).encode()+b"\n\n")
            self.wfile.flush()
        if body["messages"][-1]["content"] == "slow":
            emit("partial", None)
            time.sleep(2)
        emit("brief" if body.get("reasoning_budget_tokens") == 128 else "ok", "stop")
        self.wfile.write(b"data: [DONE]\n\n")

httpd = ThreadingHTTPServer((arg("--host"),int(arg("--port"))),Handler)
print("local test server ready", flush=True)
httpd.serve_forever()
"""


def stub_python(platform, executable, base):
    # The Windows venv redirector spawns another process. The direct child
    # must own the listening socket, just like the native Tandem executable.
    if platform == "nt" and base and Path(base).is_file():
        return str(base)
    return executable


def test_stub_interpreter_selection(tmp_path):
    direct = tmp_path / "base python.exe"
    direct.touch()
    assert stub_python("nt", "venv", direct) == str(direct)
    assert stub_python("posix", "venv", direct) == "venv"
    assert stub_python("nt", "venv", None) == "venv"


@pytest.fixture
def child(normal, tmp_path, monkeypatch):
    script = tmp_path/'tiny stub server.py'
    script.write_text(STUB, encoding='utf-8')
    start = normal.engine.start
    def launch_child(spec):
        # Replace the executable only. The reviewed flags and paths reach the process unchanged.
        assert Path(spec.argv[0]).name == 'tandem-server.exe'
        python = stub_python(os.name, sys.executable, getattr(sys, "_base_executable", None))
        start(LaunchSpec([python, "-I", "-S", "-u", str(script)] + spec.argv[1:], cwd=spec.cwd))
    monkeypatch.setattr(normal.engine, 'start', launch_child)
    return normal


def wait_for_startup(w, check):
    try:
        wait_until(check)
    except pytest.fail.Exception:
        pytest.fail("Scripted Tandem startup timed out. State: "
                    + w.engine_state.text() + " | " + w.connection_label.text()
                    + " | child running: " + str(w.engine.running), pytrace=False)


def fill(dialog, launch):
    dialog.exe.setText(launch.executable)
    dialog.model.setText(launch.model)
    dialog.port.setValue(launch.port)
    dialog.window.setValue(launch.window)
    dialog.alias.setText(launch.alias)


def test_header_starts_then_verifies_streams_and_stops(child, app, tmp_path, launch, monkeypatch):
    w = child
    assert w.tandem_button.isVisible() and w._backend().id == 'llama_cpp'
    previews = []
    def accept(dialog):
        fill(dialog, launch)
        previews.append(dialog.preview.toPlainText())
        dialog.start.click()
        return dialog.result()
    monkeypatch.setattr(TandemDialog, 'exec', accept)
    w.api_key.setText('old-key-never-use')
    w.prompt.setPlainText('story')
    w.tandem_button.click()
    assert w._loaded and w.engine.running and not w.generate_button.isEnabled()
    assert not w.tandem_button.isVisible() and w.unload_button.text() == 'Stop Tandem'
    assert w.raw_command.toPlainText() == previews[0] == launch.spec().pretty()
    assert w._backend().id == 'tandem' and not w.context.isEnabled()
    assert w.context.value() == 16384 and w.port.value() == launch.port
    wait_for_startup(w, lambda: w.engine_ready)
    assert w._server_model == launch.alias and launch.alias in w.connection_label.text()
    assert 'local test server ready' in w.engine_log.toPlainText()
    assert w.trial_button.isEnabled() and w.generate_button.isEnabled()
    w.max_tokens.setValue(4096)
    w.writing_mode.setCurrentText("Brief plan")
    w.generate_button.click()
    wait_until(lambda: w._generation_worker is None)
    assert w.response_output.toPlainText() == 'brief'
    paths = list(tmp_path.rglob('*.json'))
    assert len(paths) == 1
    row = json.loads(paths[0].read_text(encoding="utf-8"))
    assert row['backend']['id'] == 'tandem' and row['runtime'] == launch.summary()
    assert row['model']['path'] is None and launch.executable not in str(row)
    assert 'old-key-never-use' not in str(row)
    assert 'Writing requested: Brief plan' in comparison_text(paths[0])
    assert w.writing_mode.currentText()=='Default'
    w.unload_button.click()
    assert w._loaded is None and not w.engine.running and w.tandem_button.isVisible()
    assert w.unload_button.text() == 'Disconnect' and w.load_button.isEnabled()
    again = TandemDialog(w, w.settings_store, launch.port, launch.window)
    assert again.request() == launch
    again.deleteLater()


def test_stop_generation_then_retry_keeps_child(child, launch):
    w = child
    choose(w, "tandem")
    assert w._start_tandem(launch)
    wait_for_startup(w, lambda: w.engine_ready)
    old = w.engine.pid
    w.prompt.setPlainText('slow')
    w.generate_button.click()
    wait_until(lambda: w.response_output.toPlainText() == 'partial')
    w.stop_button.click()
    wait_until(lambda: w._generation_worker is None)
    assert w.engine.pid == old and w.engine_ready
    w.prompt.setPlainText('hello')
    w.generate_button.click()
    wait_until(lambda: w._generation_worker is None)
    assert 'Default' in w.run_stats.text() and w.response_output.toPlainText() == 'ok'
    w.close()
    assert not w.engine.running


def test_busy_port_and_explicit_connect_do_not_take_ownership(normal, launch, monkeypatch):
    w = normal
    with rehearsal(.01) as session:
        choose(w, 'tandem')
        w.port.setValue(session[1])
        cfg = replace(launch, port=session[1])
        assert not w._start_tandem(cfg) and not w.engine.running
        def use_existing(dialog):
            assert not dialog.start.isEnabled() and not dialog.connect_button.isHidden()
            dialog.connect_button.click()
            return dialog.result()
        monkeypatch.setattr(TandemDialog, 'exec', use_existing)
        w.tandem_button.click()
        assert w.engine_ready and not w.engine.running and w._loaded[1].external
        assert w.unload_button.text() == 'Disconnect'
        assert not w.settings_store.value('tandem/exe')
        w.unload_button.click()
        assert w.tandem_button.isVisible() and not port_free(session[1])
        w.load_button.click()
        assert w.engine_ready
        w.close()
        assert OpenAICompatibleClient().model_ids(f'http://127.0.0.1:{session[1]}/v1/models') == ['practice-only']


@pytest.mark.parametrize('alias,expected', [('wrong-model','Model ID mismatch'),('short-window','smaller than requested')])
def test_reject_wrong_server_or_context(child, launch, alias, expected):
    w = child
    choose(w, 'tandem')
    assert w._start_tandem(replace(launch, alias=alias))
    wait_for_startup(w, lambda: expected in w.connection_label.text())
    assert not w.engine_ready and not w.trial_button.isEnabled() and not w.generate_button.isEnabled()
    w.unload_button.click()
    assert not w.engine.running and w.tandem_button.isVisible()


def test_another_listener_blocks_requests(child, launch, monkeypatch):
    w = child
    choose(w, 'tandem')
    monkeypatch.setattr(ui, "check_listener", lambda *_: False)
    assert w._start_tandem(launch)
    wait_until(lambda: "does not belong" in w.connection_label.text())
    assert not w.engine_ready and not w.generate_button.isEnabled()


def test_cancel_loading_and_retry(child, launch):
    w = child
    choose(w, 'tandem')
    assert w._start_tandem(replace(launch, alias="still-loading"))
    wait_until(lambda: "Waiting for Tandem" in w.engine_state.text())
    assert w.unload_button.isEnabled() and not w.engine_ready
    w.unload_button.click()
    assert not w.engine.running and not w.engine_ready and w.tandem_button.isVisible()
    assert w._start_tandem(replace(launch, port=free_port()))
    wait_for_startup(w, lambda: w.engine_ready)
    assert w._server_model == launch.alias


def test_early_exit_and_start_failure_restore_controls(child, launch, monkeypatch):
    w = child
    choose(w, 'tandem')
    assert w._start_tandem(replace(launch, alias="exit-now"))
    wait_until(lambda: w._loaded is None)
    assert '17' in w.engine_state.text() and 'requested exit' in w.engine_log.toPlainText()
    assert w.load_button.isEnabled() and w.tandem_button.isVisible() and not w.engine_ready
    def fail(spec):
        raise OSError("launch failure")
    monkeypatch.setattr(w.engine,'start',fail)
    assert not w._start_tandem(launch)
    assert w.tandem_button.isVisible() and 'launch failure' in w.statusBar().currentMessage()


def test_launcher_profiles_validate_and_forget(normal, launch, app):
    w = normal
    d = TandemDialog(w, w.settings_store, launch.port, launch.window)
    fill(d, launch)
    d.profile.setCurrentText('Custom GGUF')
    assert d.alias.text() == 'custom-local' and not d.model.text() and d.margin.value() == 0
    d.profile.setCurrentIndex(0)
    assert d.request() == launch
    d.model.setText('bad.gguf')
    d.start.click()
    assert not d.launch and 'absolute local' in d.status.text()
    d.model.setText(launch.model)
    d.start.click()
    assert d.launch == launch
    assert not w.settings_store.value("tandem/exe")
    d.remember_launch()
    assert w.settings_store.value("tandem/exe") == launch.executable
    d.remember.setChecked(False)
    d.remember_launch()
    assert not w.settings_store.value("tandem/exe")
    d.deleteLater()


def test_cancel_does_not_launch(normal, monkeypatch):
    w = normal
    monkeypatch.setattr(TandemDialog, 'exec', lambda d: 0)
    w.tandem_button.click()
    assert not w.engine.running and w._backend().id == "llama_cpp"


def test_no_real_launch_from_practice(app):
    with rehearsal(.01) as session:
        p = ui.CloverMainWindow(practice=session)
        p.show()
        app.processEvents()
        try:
            assert not p.tandem_button.isVisible()
            p._open_tandem()
            assert p._loaded[1].id == 'practice' and not p.engine.running
        finally:
            p.close()
            p.deleteLater()
            app.processEvents()


def test_stop_server_during_request_stops_once_and_preserves_draft(child, launch, tmp_path):
    w = child
    choose(w, 'tandem')
    assert w._start_tandem(launch)
    wait_for_startup(w, lambda: w.engine_ready)
    w.prompt.setPlainText("slow")
    w.generate_button.click()
    wait_until(lambda: w.response_output.toPlainText() == 'partial')
    w.unload_button.click()
    wait_until(lambda: not w.engine.running and w._loaded is None)
    assert not w._generation_worker and w.tandem_button.isVisible()
    assert w.prompt.toPlainText() == "slow" and not list(tmp_path.rglob('*.json'))
    assert not w._stop_after_request


def test_released_port_can_start_again(normal, app):
    w = normal
    with rehearsal(.01) as session:
        d = TandemDialog(w, w.settings_store, session[1], 16384)
        d.show()
        app.processEvents()
        assert d.recheck.isActive() and not d.start.isEnabled()
    wait_until(lambda: d.start.isEnabled())
    assert not d.recheck.isActive() and not d.connect_button.isVisible()
    d.close()
    d.deleteLater()
