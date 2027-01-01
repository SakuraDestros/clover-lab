"""Offscreen writing requests, previews, Stop and optional one-shot history."""
import os
import json
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from test_workbench import app, normal, attach, choose, wait_until
from clover_lab.core.chat_store import ChatStore
from clover_lab.core.writing import WritingMode as Mode
from clover_lab.core.run_history import comparison_text
from clover_lab.practice import rehearsal
from clover_lab.ui.experiments import InputReview, CorrectionTrial


def test_writing_choice_is_temporary_and_not_saved_on_switch(normal):
    w = normal
    choose(w, 'tandem')
    assert w.writing_mode.currentIndex() == 0 and w.writing_hint.isHidden()
    w.writing_mode.setCurrentText('Brief plan')
    w.max_tokens.setValue(4096)
    assert '128 of 4,096' in w.writing_hint.text() and not w.writing_hint.isHidden()
    w.max_tokens.setValue(100)
    assert '25 of 100' in w.writing_hint.text()
    choose(w, 'strata')
    assert w.writing_mode.currentIndex() == 0
    assert w.writing_mode.findText('Brief plan') == -1
    assert w.writing_mode.findText('Prompt only') != -1
    choose(w, 'tandem')
    assert w.writing_mode.currentIndex() == 0 and w.writing_hint.isHidden()


def test_story_preview_stop_then_retry_and_restore(normal, tmp_path, monkeypatch):
    w = normal
    with rehearsal(.12) as session:
        attach(w, session)
        captured, seen = [], []
        real = w._client.stream_chat
        def capture(url, payload, **kw):
            seen.append(payload)
            return real(url, payload, **kw)
        def approve(dialog):
            captured.append(json.loads(dialog.body.toPlainText()))
            return 1
        monkeypatch.setattr(w._client, 'stream_chat', capture)
        monkeypatch.setattr(InputReview, 'exec', approve)
        w.writing_mode.setCurrentText('Brief plan')
        w.system_prompt.setPlainText('Use a warm tone.')
        w.prompt.setPlainText('Write about a lost fox.')
        w.preview_button.click()
        assert not w.writing_mode.isEnabled() and not w.max_tokens.isEnabled()
        wait_until(lambda: w.reasoning_output.toPlainText())
        assert w._wait_timer.isActive()
        w._show_wait()
        assert 'waiting for answer text' in w.run_stats.text()
        wait_until(lambda: w.response_output.toPlainText())
        assert not w._wait_timer.isActive()
        w.stop_button.click()
        wait_until(lambda: not w._generation_worker)
        assert 'Cancelled' in w.run_stats.text() and 'First answer text' in w.run_stats.text()
        assert not list(tmp_path.rglob('*.json')) and w.writing_mode.currentText() == 'Brief plan'
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert seen == [captured[0], captured[0]]
        assert w.system_prompt.toPlainText() == 'Use a warm tone.'
        assert w.writing_mode.currentText() == 'Default' and w.writing_mode.isEnabled()
        assert w.max_tokens.isEnabled() and not w._wait_timer.isActive()
        files = list(tmp_path.rglob('*.json'))
        assert len(files) == 1
        data = json.loads(files[0].read_text(encoding='utf-8'))
        assert data['writing_mode'] == 'Brief plan' and data['generation']['reasoning_budget_tokens'] == 128
        assert data['input']['messages'] == captured[0]['messages']
        summary = comparison_text(files[0])
        assert 'Writing requested: Brief plan' in summary and 'Thinking tokens: not reported' in summary
        assert Mode.BRIEF.instruction() in summary
        w.auto_record.setChecked(False)
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert 'reasoning_budget_tokens' not in seen[-1]
        assert seen[-1]['messages'][0]['content'] == 'Use a warm tone.'


def test_rejection_is_visible_with_no_automatic_resubmit(normal, tmp_path, monkeypatch):
    w = normal
    with rehearsal(.01) as session:
        attach(w, session)
        seen = []
        real = w._client.stream_chat
        def request(url, payload, **kw):
            seen.append(payload)
            if 'chat_template_kwargs' in payload:
                raise RuntimeError('Local server returned HTTP 400.')
            return real(url, payload, **kw)
        monkeypatch.setattr(w._client, 'stream_chat', request)
        w.prompt.setPlainText('Fox tale')
        w.writing_mode.setCurrentText('Write now')
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert len(seen) == 1 and not list(tmp_path.rglob('*.json'))
        assert 'Prompt only' in w.run_stats.text() and w.prompt.toPlainText() == 'Fox tale'
        assert w.writing_mode.currentText() == 'Write now'
        w.writing_mode.setCurrentText('Prompt only')
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert len(seen) == 2 and 'chat_template_kwargs' not in seen[-1]
        assert 'reasoning_budget_tokens' not in seen[-1] and w.writing_mode.currentText() == 'Default'


def test_writing_does_not_change_character_card_history_or_correction(normal, tmp_path, monkeypatch):
    w = normal
    with rehearsal(.01) as session:
        attach(w, session)
        db = w._chat_store = ChatStore(tmp_path/'writing.db')
        pid = w._profile_id = db.new_profile('Keeper')
        cid = w._chat_id = db.new_chat(pid, 'Garden')
        db.update_profile(pid, 'Be gentle.', 'Fox')
        db.append(cid, 'Name?', 'Oak')
        w._refresh_chat_view()
        original = db.context(cid, pid, '')[0]
        w.prompt.setPlainText('A fable.')
        w.writing_mode.setCurrentText('Write now')
        checks = []
        def inspect(dialog):
            checks.extend(p.as_text() for p in dialog.plans)
            return 0
        monkeypatch.setattr(CorrectionTrial, 'exec', inspect)
        w.trial_button.click()
        assert len(checks) == 3 and 'chat_template_kwargs' not in str(checks) and 'Fox' not in str(checks)
        assert w.writing_mode.currentText() == 'Write now'
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        system, history = db.context(cid, pid, '')
        assert "still returned thinking" in w.run_stats.text()
        assert system == original and history[0] == ('Name?', 'Oak')
        assert len(history) == 2 and history[-1][0] == 'A fable.'
        assert Mode.DIRECT.instruction() not in str(history) and w.writing_mode.currentText() == 'Default'
        w.writing_mode.setCurrentText('Brief plan')
        w.one_shot_button.click()
        assert w.writing_mode.currentText() == 'Default'
        w.writing_mode.setCurrentText('Brief plan')
        w.unload_button.click()
        assert w.writing_mode.currentText() == 'Default'


def test_stop_racing_with_transport_error_does_not_require_report(app):
    from clover_lab.ui.worker import GenerationWorker
    worker = GenerationWorker(None, "unused", {})
    worker.error = "simulated transport failure"
    worker.stop_event.set()
    report, error = worker.outcome()
    assert not error and report.stop_reason == 'cancelled' and not report.answer_complete
    assert report.first_answer_seconds is None and report.wall_seconds is None


def test_server_report_over_requested_budget_is_visible(normal, monkeypatch):
    w = normal
    with rehearsal(.01) as session:
        attach(w, session)
        real = w._client.stream_chat
        def overrun(*args, **kwargs):
            report = real(*args, **kwargs)
            report.completion_tokens = 300
            report.reasoning_tokens = 200
            return report
        monkeypatch.setattr(w._client, 'stream_chat', overrun)
        w.writing_mode.setCurrentText('Brief plan')
        w.prompt.setPlainText('Garden story')
        w.max_tokens.setValue(4096)
        w.auto_record.setChecked(False)
        w.generate_button.click()
        wait_until(lambda: not w._generation_worker)
        assert 'more thinking tokens than requested' in w.run_stats.text()
        assert '200 thinking tokens' in w.run_stats.text()
        assert '300 output tokens' in w.run_stats.text()
