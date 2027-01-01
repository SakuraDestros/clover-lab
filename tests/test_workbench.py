"""Offscreen Qt integration. Only fictional prompts, disposable settings and loopback servers."""
import json
import os
import time

import pytest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings, QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QFileDialog
from clover_lab.practice import rehearsal
from clover_lab.core.chat_store import ChatStore
from clover_lab.core.run_history import comparison_text
from clover_lab.core.hardware import HardwareInfo
from clover_lab.core.models import GenerationReport, BackendProbe
from clover_lab.ui import main_window as ui
from clover_lab.ui.experiments import InputReview, CorrectionTrial


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait_until(check):
    deadline = time.monotonic() + 6
    while not check():
        QApplication.processEvents()
        time.sleep(.005)
        if time.monotonic() > deadline:
            pytest.fail("Qt request did not settle")
    QApplication.processEvents()


@pytest.fixture
def normal(app, tmp_path, monkeypatch):
    # No persisted user settings, probes, binaries, presets, database or runs on the test host.
    monkeypatch.setattr(ui, 'QSettings', lambda *args: QSettings(str(tmp_path/'test.ini'), QSettings.Format.IniFormat))
    monkeypatch.setattr(ui, 'probe_hardware', lambda: HardwareInfo("Test", "Test", 1, 2.0, []))
    monkeypatch.setattr(ui, 'sample_nvidia', lambda: [])
    monkeypatch.setattr(ui, 'list_presets', lambda: [])
    from clover_lab.backends.llama_cpp import LlamaCppBackend
    monkeypatch.setattr(LlamaCppBackend, 'probe', lambda *a: BackendProbe(False, 'test'))
    from clover_lab.core import run_history
    monkeypatch.setattr(run_history, 'clover_data_dir', lambda: tmp_path)
    w = ui.CloverMainWindow()
    w.show()
    app.processEvents()
    try:
        yield w
    finally:
        w.close()
        w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()


def choose(w, backend):
    w.backend_combo.setCurrentIndex(w.backend_combo.findData(backend))
    QApplication.processEvents()


def attach(w, session):
    choose(w, "tandem")
    w.port.setValue(session[1])
    w.api_key.setText('not-a-real-test-key')
    w.load_button.click()
    assert w.engine_ready and w._loaded[0].name == 'practice-only'
    assert w._server_model == 'practice-only'


def test_disposable_session_no_probes_or_normal_recording(app, monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError('normal subsystem touched during practice')
    for fn in ['probe_hardware', 'sample_nvidia', 'list_presets', 'save_run_record']:
        monkeypatch.setattr(ui, fn, unexpected)
    with rehearsal(.008) as session:
        w = ui.CloverMainWindow(practice=session)
        w.show()
        app.processEvents()
        try:
            assert w.engine_ready
            assert w._loaded[2].context_size == 8192 and w._loaded[0].context_length == 131072
            assert not w.auto_record.isChecked() and not w.backend_combo.isVisible()
            w.prompt.setPlainText('Test')
            w.generate_button.click()
            wait_until(lambda: not w._generation_worker)
            assert "0 prior" in w.response_output.toPlainText()
            assert not list(session[0].rglob('*.json'))
        finally:
            w.close()
            app.processEvents()
    assert not session[0].exists()


def test_settings_switch_and_reopen(normal):
    w = normal
    assert w.port.value() == 8080
    w.port.setValue(8155)
    choose(w,'strata')
    assert w.port.value() == 47831 and w.context.value() == 8192
    assert not w.gpu_layers.isVisible() and w.strata_effort.isVisible()
    w.port.setValue(48120)
    w.api_key.setText('fake')
    choose(w,'tandem')
    assert not w.api_key.text() and w.port.value() == 47831 and w.context.value() == 16384
    assert not w.top_k.isVisible() and w.seed.isVisible()
    w.context.setValue(12000)
    w.api_key.setText('fake-again')
    w.port.setValue(41234)
    assert not w.api_key.text()
    w._save_settings()
    other=ui.CloverMainWindow()
    try:
        assert other.port.value()==8155
        choose(other, 'strata')
        assert other.port.value()==48120
        choose(other, 'tandem')
        assert other.port.value()==41234 and other.context.value()==12000
    finally:
        other.close()


def test_external_cap_is_a_ceiling_never_an_automatic_upgrade(normal):
    w=normal
    with rehearsal(.01) as session:
        choose(w, 'strata')
        w.port.setValue(session[1])
        w.context.setValue(262144)
        w.load_button.click()
        assert not w.engine_ready and not w.generate_button.isEnabled()
        assert "131,072" in w.statusBar().currentMessage()
        w.context.setValue(8192)
        w.load_button.click()
        assert w.engine_ready and w._loaded[2].context_size == 8192
        assert not w.context.isEnabled() and not w.preset_combo.isEnabled()
        w.unload_button.click()
        assert w.context.isEnabled() and not w.trial_button.isEnabled()
        assert ui.OpenAICompatibleClient().model_ids(f'http://127.0.0.1:{session[1]}/v1/models') == ['practice-only']
        w.load_button.click()
        assert w.engine_ready


def test_exact_review_one_shot_record_cancel_retry(normal, tmp_path, monkeypatch):
    w=normal
    with rehearsal(.025) as session:
        attach(w, session)
        requests=[]
        review=[]
        real=w._client.stream_chat
        def capture(url,payload,**kwargs):
            requests.append(payload)
            return real(url,payload,**kwargs)
        monkeypatch.setattr(w._client, "stream_chat", capture)
        def approve(dialog):
            review.append(json.loads(dialog.body.toPlainText()))
            return 1
        monkeypatch.setattr(InputReview, 'exec', approve)
        w.prompt.setPlainText(" First test ")
        w.system_prompt.setPlainText("Respond in Japanese.")
        w.preview_button.click()
        wait_until(lambda: w.response_output.toPlainText() or not w._generation_worker)
        w.stop_button.click()
        wait_until(lambda: not w._generation_worker)
        assert 'Cancelled' in w.run_stats.text() and not list(tmp_path.rglob("*.json"))
        assert w.prompt.toPlainText().strip() == "First test"
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert requests == [review[0],review[0]]
        assert 'not-a-real-test-key' not in str(review)
        files=list(tmp_path.rglob("*.json"))
        assert len(files)==1
        record = json.loads(files[0].read_text(encoding="utf-8"))
        assert record["runtime"]["advertised_context"]==131072
        assert record["runtime"]["user_session_tokens"]==16384
        assert record["report"]["answer_complete"]
        assert record["input"]["messages"] == review[0]["messages"]
        assert 'not-a-real-test-key' not in str(record)
        assert 'First answer text' in comparison_text(files[0])
        w.unload_button.click()
        assert not w.api_key.text()


def test_chat_auto_review_rejection_and_exactly_once_after_stop(normal, tmp_path, monkeypatch):
    w = normal
    with rehearsal(.025) as session:
        attach(w, session)
        db = w._chat_store = ChatStore(tmp_path / 'fictitious.sqlite3')
        p = w._profile_id = db.new_profile('Fiction')
        c = w._chat_id = db.new_chat(p, 'Inventory')
        db.update_profile(p, 'Be brief', 'Shelf 88')
        db.append(c, 'Shelf?', 'old ' * 15000)
        w._refresh_chat_view()
        w.prompt.setPlainText('Where?')
        reviews=[]
        def reject(dialog):
            reviews.append(dialog.body.toPlainText())
            return 0
        monkeypatch.setattr(InputReview, 'exec', reject)
        w.generate_button.click()
        assert not w._generation_worker and len(reviews)==1 and 'Shelf 88' in reviews[0]
        assert 'old ' not in reviews[0] and len(db.turns(c)) == 1
        monkeypatch.setattr(InputReview, 'exec', lambda d:1)
        w.generate_button.click()
        wait_until(lambda: w.response_output.toPlainText() or not w._generation_worker)
        w.stop_button.click()
        wait_until(lambda: not w._generation_worker)
        assert len(db.turns(c))==1 and w.prompt.toPlainText()=='Where?'
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert len(db.turns(c))==2 and not w.prompt.toPlainText()
        assert '0 prior' in db.turns(c)[-1][1] and 'timing signal' not in str(db.turns(c))
        w.system_prompt.setPlainText("Character context")
        w.one_shot_button.click()
        assert not w.system_prompt.toPlainText() and not w.response_output.toPlainText()
        assert not w.chat_transcript.toPlainText()
        assert not list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize('reason', ['length', 'stop', 'exception'])
def test_incomplete_cannot_be_promoted_to_run_or_chat(normal, tmp_path, monkeypatch, reason):
    w=normal
    with rehearsal(.005) as session:
        attach(w,session)
        def fake(url, payload, on_text, **kwargs):
            on_text('draft')
            if reason == 'exception':
                raise RuntimeError('unexpected model')
            return GenerationReport(stop_reason=reason, answer_complete=False)
        monkeypatch.setattr(w._client,'stream_chat',fake)
        w.prompt.setPlainText('Please retry')
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        db = w._chat_store = ChatStore(tmp_path/'demo.db')
        w._profile_id = db.new_profile('Story')
        w._chat_id = db.new_chat(w._profile_id, 'Test')
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert not db.turns(w._chat_id) and not list(tmp_path.rglob('*.json'))
        assert w.prompt.toPlainText() == 'Please retry'
        assert "Draft only" in w.run_stats.text()


def test_trial_interruption_and_export_are_separate_from_user_context(normal, tmp_path, monkeypatch):
    w=normal
    with rehearsal(.02) as session:
        attach(w, session)
        w.prompt.setPlainText('draft never sent')
        w.system_prompt.setPlainText('user instructions never sent')
        db=w._chat_store=ChatStore(tmp_path/'empty.db')
        w._profile_id=db.new_profile('Card')
        w._chat_id=db.new_chat(w._profile_id,'Local')
        db.update_profile(w._profile_id,'tone hidden','note hidden')
        def inspect(dialog):
            dialog.show()
            QApplication.processEvents()
            dialog.run.click()
            wait_until(lambda: dialog.rows[0].answer.toPlainText() or not dialog.worker)
            dialog.stop.click()
            wait_until(lambda: not dialog.worker)
            assert not dialog.export.isEnabled() and not dialog.results
            dialog.run.click()
            wait_until(lambda: not dialog.worker)
            assert len(dialog.results)==3 and dialog.export.isEnabled()
            assert '83' in dialog.results[0]['answer']
            assert '47' in dialog.results[1]['answer']
            assert 'know' in dialog.results[2]['answer']
            dialog.export.click()
            return 0
        destination=tmp_path/'set.json'
        monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *args:(str(destination), ''))
        monkeypatch.setattr(CorrectionTrial,'exec',inspect)
        w._experiment()
        raw=destination.read_text(encoding='utf-8')
        assert all(secret not in raw for secret in ('never sent','hidden','not-a-real-test-key','reasoning_content'))
        view=comparison_text(destination)
        assert 'Correction test' in view and 'locker 83' in view and 'locker 47' in view
        assert not db.turns(w._chat_id) and w.prompt.toPlainText()=='draft never sent'
        assert w.generate_button.isEnabled() and len(list(tmp_path.rglob('*.json')))==1


def test_old_run_is_still_readable(tmp_path):
    p=tmp_path/'old.json'
    p.write_text(json.dumps(dict(schema_version=1, model=dict(name="Old model"),
                                 output=dict(response="Old answer"), report=dict(ttft_seconds=.1))))
    view=comparison_text(p)
    assert "Old model" in view and "Old answer" in view and "First answer text: unavailable" in view


def test_fresh_chat_from_review_keeps_draft_and_never_sends(normal, tmp_path, monkeypatch):
    w = normal
    with rehearsal(.01) as session:
        attach(w, session)
        db = w._chat_store = ChatStore(tmp_path / 'draft.db')
        p = w._profile_id = db.new_profile('Inventory')
        old = w._chat_id = db.new_chat(p, 'Before correction')
        db.update_profile(p, 'Be brief', 'Shelf 31')
        db.append(old, 'Location?', 'Shelf 19')
        w._refresh_chat_view()
        w.prompt.setPlainText('Which shelf?')
        viewed=[]
        def inspect(dialog):
            viewed.append(json.loads(dialog.body.toPlainText()))
            if len(viewed)==1:
                dialog.fresh.click()
                return dialog.result()
            return 0
        monkeypatch.setattr(InputReview, 'exec', inspect)
        w.preview_button.click()
        assert len(viewed)==2 and "Shelf 19" in str(viewed[0]) and "Shelf 19" not in str(viewed[1])
        assert "Shelf 31" in str(viewed[1]) and w.prompt.toPlainText()=='Which shelf?'
        assert not w._generation_worker and not db.turns(w._chat_id)
        assert w._chat_id!=old and db.turns(old)==[('Location?', 'Shelf 19')]


def test_managed_child_discovery_stream_and_unload(normal, tmp_path, monkeypatch):
    # Exercise the actual owned child lifecycle with a tiny stand-in for llama-server.
    import socket
    import sys
    from clover_lab.backends.base import LaunchSpec
    from clover_lab.core.models import ModelRecord, ModelFormat
    w = normal
    script = tmp_path / 'stub.py'
    script.write_text('''
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        data={'/v1/models': {'data': [{'id':'local-test'}]}, '/health': {'status':'ok'}}.get(self.path,{})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if body['model'] != 'local-test':
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        event=dict(model='local-test', choices=[dict(delta=dict(content='managed reply'),finish_reason='stop')])
        self.wfile.write(b'data: '+json.dumps(event).encode()+b'\\n\\ndata: [DONE]\\n\\n')
ThreadingHTTPServer(('127.0.0.1',int(sys.argv[1])),Handler).serve_forever()
''', encoding='utf-8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    backend=w._backend()
    model=ModelRecord("sample", tmp_path/'no-weights.gguf', ModelFormat.GGUF, 0)
    monkeypatch.setattr(w, '_selected_model', lambda: model)
    monkeypatch.setattr(backend, 'probe', lambda: BackendProbe(True, 'stand-in'))
    monkeypatch.setattr(backend, 'build_launch_spec',
                        lambda model,settings: LaunchSpec([sys.executable, str(script), str(port)]))
    w.auto_record.setChecked(False)
    w.port.setValue(port)
    w.load_button.click()
    wait_until(lambda: w.engine_ready)
    assert w.engine.running and w._server_model == "local-test" and not w.context.isEnabled()
    w.prompt.setPlainText('Hello')
    w.generate_button.click()
    wait_until(lambda: not w._generation_worker)
    assert w.response_output.toPlainText() == 'managed reply'
    assert "First answer text" in w.run_stats.text()
    w.unload_button.click()
    assert not w.engine.running and w.context.isEnabled() and not w.trial_button.isEnabled()
    assert "Unloaded" in w.engine_state.text()
