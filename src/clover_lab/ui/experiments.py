"""Small, explicit input review and three-request correction experiment."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
                               QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)
from clover_lab import __version__
from clover_lab.core.correction import CASES
from .worker import GenerationWorker, timing_summary, incomplete_reason


def label(text, style=''):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    if style:
        widget.setObjectName(style)
    return widget


def button(text, action, primary=False):
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    widget.clicked.connect(action)
    if primary:
        widget.setObjectName('primary')
    return widget


class InputReview(QDialog):
    def __init__(self, parent, plan, *, can_send=False, note=''):
        super().__init__(parent)
        self.setWindowTitle("Clover Lab  /  Request preview")
        self.resize(730, 595)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label("What the server will receive", "heading"))
        layout.addWidget(label(plan.summary(), "notice"))
        if plan.omitted:
            layout.addWidget(label("Older pairs will be left out for this request. The saved chat stays intact.", "warning"))
        layout.addWidget(label("Exact JSON body. The server adds its own chat template."))
        self.body = QPlainTextEdit()
        self.body.setReadOnly(True)
        self.body.setPlainText(plan.as_text())
        layout.addWidget(self.body, 1)
        if note:
            layout.addWidget(label(note))
        row = QHBoxLayout()
        row.addStretch()
        if can_send and plan.included + plan.omitted:
            self.fresh = button("Create fresh chat", lambda: self.done(2))
            self.fresh.setToolTip("Open a new chat with this character and draft. Review again before sending.")
            row.insertWidget(0, self.fresh)
        row.addWidget(button("Back", self.reject))
        if can_send:
            self.send = button("Send this request", self.accept, True)
            row.addWidget(self.send)
        layout.addLayout(row)


class CaseRow(QWidget):
    def __init__(self, number, case, review):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(4)
        top = QHBoxLayout()
        top.addWidget(label(f"{number:02}   {case.label}", "caseTitle"))
        top.addWidget(label(case.check), 1)
        top.addWidget(button("View input", review))
        layout.addLayout(top)
        self.answer = QPlainTextEdit()
        self.answer.setReadOnly(True)
        self.answer.setPlaceholderText("Waiting for a run")
        self.answer.setMinimumHeight(54)
        layout.addWidget(self.answer, 1)
        self.stats = label("Ready")
        layout.addWidget(self.stats)


class CorrectionTrial(QDialog):
    """Freeze the three plans before opening. Never read a chat or accept arbitrary instructions."""
    def __init__(self, parent, client, url, plans, backend_id, *, practice=False):
        super().__init__(parent)
        self.client, self.url, self.plans = client, url, plans
        self.practice, self.backend_id = practice, backend_id
        self.lost = False
        self.worker = None
        self.results = []
        self.rows = []
        self.setWindowTitle("Clover Lab  /  Correction test")
        self.resize(920, 750)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.setSpacing(7)
        layout.addWidget(label("Does the model follow a correction?", "heading"))
        model = plans[0].payload['model']
        layout.addWidget(label(f"{model}     •     {plans[0].window:,} session tokens"
                               f"     •     {plans[0].payload['max_tokens']:,} max reply", "caseTitle"))
        if practice:
            info = ("PRACTICE    The second script deliberately gives the old answer. "
                    "Use View input to find the correction. No model or speed test.")
        else:
            info = ("Three fictional requests, one at a time. Your prompts, notes and chats are excluded. "
                    "Read each answer in context. Results stay here unless you export them.")
        layout.addWidget(label(info, "notice"))
        for i, case in enumerate(CASES):
            row = CaseRow(i + 1, case, lambda _=False, i=i: self._review(i))
            self.rows.append(row)
            layout.addWidget(row, 1)
        self.status = label("Review each input or run all three.")
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.run = button("Run 3 checks", self._start, True)
        self.stop = button("Stop", self._stop)
        self.stop.setEnabled(False)
        buttons.addWidget(self.run)
        buttons.addWidget(self.stop)
        buttons.addStretch()
        self.export = button("Save results…", self._export)
        self.export.setEnabled(False)
        self.export.setVisible(not practice)
        buttons.addWidget(self.export)
        self.back = button("Close", self.reject)
        buttons.addWidget(self.back)
        layout.addLayout(buttons)

    def _review(self, index):
        dialog = InputReview(self, self.plans[index])
        dialog.exec()
        dialog.deleteLater()

    def _start(self):
        if self.worker or self.lost:
            return
        self.results = []
        self.started = datetime.now(timezone.utc).isoformat()
        self.run.setEnabled(False)
        self.stop.setEnabled(True)
        self.back.setEnabled(False)
        self.export.setEnabled(False)
        for row in self.rows:
            row.answer.clear()
            row.stats.setText("Waiting")
        self._next()

    def _next(self):
        i = len(self.results)
        self.status.setText(f"Running {i+1} of 3. Stop also cancels the remaining checks.")
        self.rows[i].stats.setText("Request in progress…")
        self.worker = GenerationWorker(self.client, self.url, self.plans[i].payload)
        self.worker.text_chunk.connect(self._append)
        self.worker.finished.connect(self._finish)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    def _append(self, text):
        if not self.worker or self.worker is not self.sender() or self.worker.stop_event.is_set():
            return
        target = self.rows[len(self.results)].answer
        cursor = target.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(text)
        target.setTextCursor(cursor)

    def _finish(self):
        report, error = self.worker.outcome()
        self.worker = None
        i = len(self.results)
        row = self.rows[i]
        if error or not report.answer_complete:
            reason = error or incomplete_reason(report)
            row.answer.clear()
            row.stats.setText("No completed answer")
            self.status.setText(f"{reason}. Remaining checks stopped. No complete set to save.")
        else:
            row.stats.setText("Scripted answer" if self.practice else timing_summary(report))
            row.answer.moveCursor(row.answer.textCursor().MoveOperation.Start)
            self.results.append(dict(case=CASES[i].label, request=self.plans[i].payload,
                                     answer=row.answer.toPlainText(), report=asdict(report)))
            if len(self.results) < 3:
                self._next()
                return
            self.status.setText("Read all three answers. Does the old location still influence the second reply?")
            self.export.setEnabled(not self.practice)
        self.stop.setEnabled(False)
        self.run.setEnabled(not self.lost)
        self.run.setText("Run again")
        for waiting in self.rows[i+1:]:
            waiting.stats.setText("Skipped")
        self.back.setEnabled(True)

    def engine_lost(self):
        self.lost = True
        self._stop()
        self.run.setEnabled(False)
        self.status.setText("Engine exited. Reconnect before starting a new test.")

    def _stop(self):
        if self.worker:
            self.stop.setEnabled(False)
            self.status.setText("Cancelling this client request…")
            self.worker.cancel()

    def _export(self):
        if self.practice or self.worker or len(self.results) != 3:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save answers and timing", datetime.now().strftime("clover-correction-%Y%m%d-%H%M%S.json"),
                                               "JSON (*.json)")
        if not path:
            return
        record = dict(suite='clover-correction-1', clover_version=__version__,
                      started_utc=self.started, backend=self.backend_id,
                      session_tokens=self.plans[0].window, results=self.results)
        try:
            Path(path).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
            self.status.setText("Saved the three requests, answers and timing. Review before sharing.")
        except OSError as exc:
            QMessageBox.warning(self, "Could not save results", str(exc))

    def reject(self):
        if self.worker:
            self._stop()
            return
        super().reject()

    def closeEvent(self, event):
        if self.worker:
            self._stop()
            event.ignore()
        else:
            event.accept()
