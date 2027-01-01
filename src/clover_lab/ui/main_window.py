from __future__ import annotations

import threading
import time
from datetime import datetime
from clover_lab import __version__
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QObject, QSettings, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QMessageBox,
    QScrollArea,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from clover_lab.backends.registry import built_in_backends
from clover_lab.backends.external import PracticeBackend
from clover_lab.backends.tandem import LaunchedTandem, port_free, check_listener
from .tandem import TandemDialog
from clover_lab.core.planning import plan_request, session_window
from clover_lab.core.writing import WritingMode
from clover_lab.core.correction import prepare_cases
from .worker import GenerationWorker, timing_summary, incomplete_reason
from .experiments import CorrectionTrial, InputReview
from clover_lab.core.chat_store import ChatStore
from clover_lab.core.hardware import probe_hardware
from clover_lab.core.diagnostics import export_support_bundle, port_is_available
from clover_lab.core.http_api import HealthResult, OpenAICompatibleClient
from clover_lab.core.metrics import llama_summary, parse_prometheus
from clover_lab.core.model_scanner import scan_models
from clover_lab.core.models import GenerationReport, GenerationSettings, ReasoningMode, RuntimeSettings, ModelRecord, ModelFormat
from clover_lab.core.process_manager import EngineProcess
from clover_lab.core.presets import list_presets, load_preset, save_preset
from clover_lab.core.run_history import build_run_record, save_run_record
from clover_lab.core.telemetry import sample_nvidia


class SafeSpinBox(QSpinBox):
    def wheelEvent(self, event):
        event.ignore()

class SafeDoubleSpinBox(QDoubleSpinBox):
    def wheelEvent(self, event):
        event.ignore()

class SafeComboBox(QComboBox):
    def wheelEvent(self, event):
        event.ignore()

class UiSignals(QObject):
    engine_log = Signal(str)
    engine_exit = Signal(int)
    health = Signal(object)
    metrics = Signal(str)


class CloverMainWindow(QMainWindow):
    def __init__(self, practice=None) -> None:
        super().__init__()
        self.practice = practice
        self.setWindowTitle(f"Clover Lab {__version__}" + ("   /   Scripted practice" if practice else ""))
        self.resize(1450 if not practice else 1180, 900)
        self.backends = [PracticeBackend()] if practice else built_in_backends()
        self.models = []
        self._active_backend_id = None
        self._connections = {}
        self._server_model = None
        self._trial = None
        self.settings_store = (QSettings(str(practice[0] / "settings.ini"), QSettings.Format.IniFormat)
                               if practice else QSettings("CloverLab", "CloverLab-0.0.6"))
        self.dark_mode = str(self.settings_store.value("ui/dark_mode", "false")).lower() == "true"
        self.engine_ready = False
        self._health_inflight = False
        self._generation_worker: GenerationWorker | None = None
        self._client = OpenAICompatibleClient()
        self._chat_store = None
        self._chat_id = None
        self._profile_id = None
        self._pending_chat = None
        self._loaded = None
        self._health_epoch = 0
        self._launch_time = 0.
        self._stop_after_request = False
        self._run_snapshot = None
        self._reply_clock = QElapsedTimer()
        self._wait_timer = QTimer(self)
        self._wait_timer.setInterval(250)
        self._wait_timer.timeout.connect(self._show_wait)
        self._preset_paths: list[Path | None] = []

        self.signals = UiSignals()
        self.signals.engine_log.connect(self._append_engine_log)
        self.signals.engine_exit.connect(self._engine_exited)
        self.signals.health.connect(self._health_result)
        self.signals.metrics.connect(self._set_metrics_text)
        self.engine = EngineProcess(on_log=self.signals.engine_log.emit, on_exit=self.signals.engine_exit.emit)

        self._build_ui()
        if not practice:
            self._restore_settings()
            self._refresh_presets()
        self._backend_changed()
        self._apply_theme()
        if not practice:
            self._refresh_hardware()
            if self.model_root.text().strip() and Path(self.model_root.text().strip()).exists():
                self._scan()
        else:
            self.hardware_text.setPlainText("Practice does not probe your hardware.")
            self.live_telemetry.setText("")

        self.health_timer = QTimer(self)
        self.health_timer.setInterval(700)
        self.health_timer.timeout.connect(self._schedule_health_probe)

        self.telemetry_timer = QTimer(self)
        self.telemetry_timer.setInterval(1500)
        self.telemetry_timer.timeout.connect(self._refresh_live_telemetry)
        if practice:
            self._load_engine()

    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("☘ Clover Lab")
        title.setStyleSheet("font-size: 19pt; font-weight: 700;")
        subtitle = QLabel("PRACTICE    /    Scripted replies" if self.practice else "Local inference workbench")
        subtitle.setStyleSheet("font-size: 10pt;")
        header.addWidget(title)
        header.addWidget(subtitle)
        header.addStretch(1)
        self.trial_button = QPushButton("Correction test…")
        self.trial_button.setEnabled(False)
        self.trial_button.clicked.connect(self._experiment)
        self.trial_button.setToolTip("Compare a fresh chat, a stale reply and a missing record on the connected model.")
        self.trial_button.setObjectName("primary")
        self.live_telemetry = QLabel("GPU telemetry idle")
        header.addWidget(self.live_telemetry)
        self.tandem_button = QPushButton("Start Tandem…")
        self.tandem_button.setObjectName("primary")
        self.tandem_button.setToolTip("Choose a local server and GGUF. Use Connect for a running server.")
        self.tandem_button.clicked.connect(self._open_tandem)
        self.tandem_button.setVisible(not self.practice)
        header.addWidget(self.tandem_button)
        self.theme_button = QPushButton("☀ Soft Daylight" if self.dark_mode else "🌙 Easy on the Eyes")
        self.theme_button.clicked.connect(self._toggle_theme)
        header.addWidget(self.trial_button)
        header.addWidget(self.theme_button)
        layout.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.model_library = self._model_panel()
        splitter.addWidget(self.model_library)
        splitter.addWidget(self._workspace_panel())
        splitter.addWidget(self._settings_panel())
        splitter.setSizes([285, 690, 440])
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)

        self.setCentralWidget(root)
        self.statusBar().showMessage("Clover is ready. Select a GGUF model and load llama.cpp when available.")

    def _model_panel(self) -> QWidget:
        box = QGroupBox("Model Library")
        layout = QVBoxLayout(box)

        row = QHBoxLayout()
        self.model_root = QLineEdit()
        self.model_root.setPlaceholderText("Folder…")
        choose = QPushButton("Browse")
        choose.clicked.connect(self._choose_model_root)
        scan = QPushButton("Scan")
        scan.clicked.connect(self._scan)
        row.addWidget(self.model_root, 1)
        row.addWidget(choose)
        row.addWidget(scan)
        layout.addLayout(row)

        self.model_table = QTableWidget(0, 3)
        self.model_table.setHorizontalHeaderLabels(["Model", "Format", "GiB"])
        self.model_table.horizontalHeader().setStretchLastSection(False)
        self.model_table.horizontalHeader().setSectionResizeMode(0, self.model_table.horizontalHeader().ResizeMode.Stretch)
        for col in (1, 2):
            header = self.model_table.horizontalHeader()
            header.setSectionResizeMode(col, header.ResizeMode.ResizeToContents)
        self.model_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.model_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.model_table.itemSelectionChanged.connect(self._update_command)
        layout.addWidget(self.model_table, 1)

        self.model_detail = QLabel("No model selected")
        self.model_detail.setWordWrap(True)
        self.model_detail.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.model_detail)
        return box

    def _workspace_panel(self) -> QWidget:
        box = QGroupBox("Workbench")
        layout = QVBoxLayout(box)
        tabs = QTabWidget()

        prompt_tab = QWidget()
        prompt_layout = QVBoxLayout(prompt_tab)
        chat_row = QHBoxLayout()
        self.chat_button = QPushButton("Chats && Characters…")
        self.chat_button.clicked.connect(self._choose_chat)
        self.chat_status = QLabel("One-shot prompt (no chat history)")
        self.chat_status.setWordWrap(True)
        self.chat_status.setTextFormat(Qt.TextFormat.PlainText)
        chat_row.addWidget(self.chat_button)
        chat_row.addWidget(self.chat_status, 1)
        self.one_shot_button = QPushButton("One-shot")
        self.one_shot_button.setToolTip("Leave the character and clear this workspace, including unsent drafts.")
        self.one_shot_button.clicked.connect(self._one_shot)
        chat_row.addWidget(self.one_shot_button)
        prompt_layout.addLayout(chat_row)
        self.chat_transcript = QPlainTextEdit()
        self.chat_transcript.setReadOnly(True)
        self.chat_transcript.setMaximumHeight(115)
        self.chat_transcript.hide()
        prompt_layout.addWidget(self.chat_transcript)
        prompt_layout.addWidget(QLabel("System prompt"))
        self.system_prompt = QPlainTextEdit()
        self.system_prompt.setPlaceholderText("Optional system prompt")
        self.system_prompt.setMaximumHeight(95)
        prompt_layout.addWidget(self.system_prompt)
        prompt_layout.addWidget(QLabel("Prompt"))
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Type a fictional message to try the controls…" if self.practice
                                       else "Type a prompt for the loaded model…")
        self.prompt.setMaximumHeight(145)
        prompt_layout.addWidget(self.prompt)

        buttons = QHBoxLayout()
        self.preview_button = QPushButton("Review input…")
        self.preview_button.clicked.connect(self._preview)
        self.preview_button.setEnabled(False)
        self.generate_button = QPushButton("Generate")
        self.generate_button.setObjectName("primary")
        self.generate_button.setEnabled(False)
        self.generate_button.clicked.connect(self._generate)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop_generation)
        buttons.addWidget(self.generate_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.preview_button)
        buttons.addStretch(1)
        self.run_stats = QLabel("No run yet")
        self.run_stats.setWordWrap(True)
        self.run_stats.setTextFormat(Qt.TextFormat.PlainText)
        self.run_stats.setObjectName("stats")
        prompt_layout.addLayout(buttons)
        prompt_layout.addWidget(self.run_stats)

        prompt_layout.addWidget(QLabel("Reasoning / thinking stream"))
        self.reasoning_output = QPlainTextEdit()
        self.reasoning_output.setReadOnly(True)
        self.reasoning_output.setMaximumHeight(115)
        prompt_layout.addWidget(self.reasoning_output)
        prompt_layout.addWidget(QLabel("Response"))
        self.response_output = QPlainTextEdit()
        self.response_output.setReadOnly(True)
        prompt_layout.addWidget(self.response_output, 1)
        tabs.addTab(prompt_tab, "Prompt")

        raw_tab = QWidget()
        raw_layout = QVBoxLayout(raw_tab)
        raw_layout.addWidget(QLabel("Generated backend launch command"))
        self.raw_command = QPlainTextEdit()
        self.raw_command.setReadOnly(True)
        raw_layout.addWidget(self.raw_command)
        self.command_notes = QLabel("")
        self.command_notes.setWordWrap(True)
        raw_layout.addWidget(self.command_notes)
        copy_button = QPushButton("Copy Command")
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.raw_command.toPlainText()))
        raw_layout.addWidget(copy_button)
        self.raw_tab = raw_tab
        tabs.addTab(raw_tab, "Raw Command")

        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)
        self.engine_log = QPlainTextEdit()
        self.engine_log.setReadOnly(True)
        self.engine_log.setMaximumBlockCount(4000)
        log_layout.addWidget(self.engine_log)
        clear_log = QPushButton("Clear View")
        clear_log.clicked.connect(self.engine_log.clear)
        log_layout.addWidget(clear_log)
        tabs.addTab(log_tab, "Engine Log")

        info_tab = QWidget()
        info_layout = QVBoxLayout(info_tab)
        self.hardware_text = QPlainTextEdit()
        self.hardware_text.setReadOnly(True)
        self.backend_text = QPlainTextEdit()
        self.backend_text.setReadOnly(True)
        self.metrics_text = QPlainTextEdit()
        self.metrics_text.setReadOnly(True)
        info_layout.addWidget(QLabel("Hardware"))
        info_layout.addWidget(self.hardware_text)
        info_layout.addWidget(QLabel("Backends"))
        info_layout.addWidget(self.backend_text)
        info_layout.addWidget(QLabel("Latest backend metrics"))
        info_layout.addWidget(self.metrics_text)
        diagnostics_button = QPushButton("Export Diagnostics…")
        diagnostics_button.setToolTip("Save a troubleshooting bundle without prompts, generated responses, or run history.")
        diagnostics_button.clicked.connect(self._export_diagnostics)
        info_layout.addWidget(diagnostics_button)
        tabs.addTab(info_tab, "System")

        compare = QWidget()
        compare_layout = QVBoxLayout(compare)
        explanation = QLabel('Open two saved one-shot runs or correction tests to compare answers and timings. Check the model IDs and settings before comparing speeds.')
        explanation.setWordWrap(True)
        compare_layout.addWidget(explanation)
        columns = QHBoxLayout()
        for label in ('Run A', 'Run B'):
            column = QVBoxLayout()
            button = QPushButton('Open ' + label + '…')
            view = QPlainTextEdit(); view.setReadOnly(True)
            button.clicked.connect(lambda checked=False, target=view: self._open_comparison(target))
            column.addWidget(button); column.addWidget(view)
            columns.addLayout(column, 1)
        compare_layout.addLayout(columns, 1)
        if not self.practice:
            tabs.addTab(compare, 'Compare Runs')
        else:
            for tab in (raw_tab, log_tab, info_tab):
                tabs.setTabVisible(tabs.indexOf(tab), False)
            tabs.tabBar().hide()
        layout.addWidget(tabs)
        return box

    def _open_comparison(self, view):
        from clover_lab.core.run_history import clover_data_dir, comparison_text
        path, _ = QFileDialog.getOpenFileName(self, 'Open saved run', str(clover_data_dir() / 'runs'), 'Run JSON (*.json)')
        if path:
            try: view.setPlainText(comparison_text(path))
            except Exception as exc: QMessageBox.warning(self, 'Invalid run record', str(exc))

    def _settings_panel(self) -> QWidget:
        outer = QGroupBox("Engine and settings")
        layout = QVBoxLayout(outer)
        form = self.engine_form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        preset_row = QHBoxLayout()
        self.preset_combo = SafeComboBox()
        self.preset_combo.currentIndexChanged.connect(self._preset_selected)
        save_preset_button = self.save_preset_button = QPushButton("Save As…")
        save_preset_button.clicked.connect(self._save_preset_as)
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(save_preset_button)
        self.preset_row = preset_row

        self.backend_combo = SafeComboBox()
        for backend in self.backends:
            self.backend_combo.addItem(backend.display_name, backend.id)
        self.backend_combo.currentIndexChanged.connect(self._backend_changed)
        self.backend_combo.setMinimumContentsLength(14)
        self.backend_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        form.addRow("Backend", self.backend_combo)
        form.addRow("Preset", preset_row)

        executable_row = QHBoxLayout()
        self.backend_executable = QLineEdit()
        self.backend_executable.setPlaceholderText("Auto-detect from PATH")
        self.backend_executable.textChanged.connect(self._backend_executable_changed)
        browse_executable = self.browse_executable = QPushButton("Browse")
        browse_executable.clicked.connect(self._choose_backend_executable)
        executable_row.addWidget(self.backend_executable, 1)
        executable_row.addWidget(browse_executable)
        self.executable_row = executable_row
        form.addRow("Executable", executable_row)

        self.port = SafeSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(8080)
        form.addRow("Server port", self.port)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("Optional; session only")
        self.port.valueChanged.connect(lambda *_: self.api_key.clear())
        form.addRow("Local API key", self.api_key)
        self.external_hint = QLabel("Start the server separately; Clover connects to 127.0.0.1. Configure model and runtime in that server.")
        self.external_hint.setWordWrap(True)
        form.addRow(self.external_hint)
        self.strata_effort = SafeComboBox()
        self.strata_effort.addItems(['default','none','low','medium','high'])
        form.addRow('Strata thinking', self.strata_effort)

        self.context = SafeSpinBox()
        self.context.setRange(512, 1048576)
        self.context.setSingleStep(1024)
        self.context.setValue(8192)
        self.connection_label = QLabel()
        self.connection_label.setObjectName("notice")
        self.connection_label.setTextFormat(Qt.TextFormat.PlainText)
        self.connection_label.setWordWrap(True)
        form.addRow("Context", self.context)
        form.addRow(self.connection_label)

        self.threads = SafeSpinBox()
        self.threads.setRange(-1, 512)
        self.threads.setValue(-1)
        self.threads.setSpecialValueText("Auto")
        form.addRow("Threads", self.threads)

        self.batch = SafeSpinBox()
        self.batch.setRange(32, 65536)
        self.batch.setValue(2048)
        form.addRow("Batch", self.batch)

        self.ubatch = SafeSpinBox()
        self.ubatch.setRange(32, 65536)
        self.ubatch.setValue(512)
        form.addRow("uBatch", self.ubatch)

        self.gpu_layers = QLineEdit("auto")
        self.gpu_layers.setPlaceholderText("auto / all / number")
        form.addRow("GPU layers", self.gpu_layers)

        self.flash = SafeComboBox()
        self.flash.addItems(["auto", "on", "off"])
        form.addRow("Flash Attention", self.flash)

        self.cache_k = SafeComboBox()
        self.cache_v = SafeComboBox()
        cache_types = ["f16", "bf16", "q8_0", "q5_1", "q5_0", "q4_1", "q4_0", "iq4_nl", "f32"]
        self.cache_k.addItems(cache_types)
        self.cache_v.addItems(cache_types)
        form.addRow("KV cache K", self.cache_k)
        form.addRow("KV cache V", self.cache_v)

        self.cpu_moe = QCheckBox("Keep experts in RAM")
        form.addRow("CPU MoE", self.cpu_moe)

        self.cpu_moe_layers = SafeSpinBox()
        self.cpu_moe_layers.setRange(0, 512)
        self.cpu_moe_layers.setToolTip("First N MoE layers on CPU; ignored when all CPU MoE is selected")
        form.addRow("CPU MoE layers", self.cpu_moe_layers)
        self.parallel_slots = SafeSpinBox()
        self.parallel_slots.setRange(1, 16)
        form.addRow("Server slots", self.parallel_slots)
        self.engram_path = QLineEdit()
        self.engram_path.setPlaceholderText("Optional external table path")
        engram_row = QHBoxLayout()
        engram_row.addWidget(self.engram_path, 1)
        engram_browse = self.engram_browse = QPushButton("Browse")
        def browse_table():
            path, _ = QFileDialog.getOpenFileName(self, "External GGUF table", "", "All files (*)")
            if path: self.engram_path.setText(path)
        engram_browse.clicked.connect(browse_table)
        engram_row.addWidget(engram_browse)
        self.engram_row = engram_row
        form.addRow("Engram / PLE", engram_row)
        self.lazy_mode = SafeComboBox()
        self.lazy_mode.addItems(["", "auto", "on", "off"])
        form.addRow("Lazy loading", self.lazy_mode)
        self.mtp_draft_tokens = SafeSpinBox()
        self.mtp_draft_tokens.setRange(0, 16)
        self.mtp_draft_tokens.setToolTip("0 = disabled; enable only with a compatible model/build")
        form.addRow("MTP draft tokens", self.mtp_draft_tokens)
        self.reasoning = SafeComboBox()
        self.reasoning.addItems(["auto", "on", "off"])
        form.addRow("Reasoning", self.reasoning)

        self.reasoning_effort = SafeComboBox()
        self.reasoning_effort.addItems(["default", "minimal", "low", "medium", "high", "xhigh", "max"])
        form.addRow("Reasoning effort", self.reasoning_effort)
        layout.addLayout(form)

        generation_box = QGroupBox("Generation")
        generation_form = self.gen_form = QFormLayout(generation_box)
        generation_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.max_tokens = SafeSpinBox()
        self.max_tokens.setRange(1, 131072)
        self.max_tokens.setValue(512)
        generation_form.addRow("Max tokens", self.max_tokens)
        self.writing_mode = SafeComboBox()
        self.writing_mode.setAccessibleName("Writing for the next reply")
        self.writing_mode.setToolTip("One reply only. Review input shows what will be sent. "
                                     "Correction tests ignore this setting.")
        generation_form.addRow("Writing", self.writing_mode)
        self.writing_hint = QLabel()
        self.writing_hint.setObjectName("notice")
        self.writing_hint.setWordWrap(True)
        generation_form.addRow(self.writing_hint)
        self.writing_mode.currentIndexChanged.connect(self._writing_changed)
        self.max_tokens.valueChanged.connect(self._writing_changed)

        self.temperature = self._double_spin(0.0, 5.0, 0.7, 0.05)
        self.top_p = self._double_spin(0.0, 1.0, 0.95, 0.01)
        self.min_p = self._double_spin(0.0, 1.0, 0.05, 0.01)
        self.repeat_penalty = self._double_spin(0.0, 4.0, 1.0, 0.05)
        self.top_k = SafeSpinBox()
        self.top_k.setRange(0, 10000)
        self.top_k.setValue(40)
        self.seed = SafeSpinBox()
        self.seed.setRange(-1, 2147483647)
        self.seed.setValue(-1)
        self.seed.setSpecialValueText("Random")
        generation_form.addRow("Temperature", self.temperature)
        generation_form.addRow("Top P", self.top_p)
        generation_form.addRow("Top K", self.top_k)
        generation_form.addRow("Min P", self.min_p)
        generation_form.addRow("Repeat penalty", self.repeat_penalty)
        generation_form.addRow("Seed", self.seed)
        self.auto_record = QCheckBox("Save one-shot runs locally")
        self.auto_record.setToolTip("Stores the full one-shot input, reasoning and reply in plaintext. Chats save separately.")
        self.auto_record.setChecked(True)
        generation_form.addRow(self.auto_record)
        layout.addWidget(generation_box)

        engine_buttons = QHBoxLayout()
        self.load_button = QPushButton("Load Engine")
        self.load_button.clicked.connect(self._load_engine)
        self.unload_button = QPushButton("Unload")
        self.unload_button.setEnabled(False)
        self.unload_button.clicked.connect(self._unload_engine)
        engine_buttons.addWidget(self.load_button)
        engine_buttons.addWidget(self.unload_button)
        layout.insertLayout(0, engine_buttons)

        self.engine_state = QLabel("● Stopped")
        self.engine_state.setWordWrap(True)
        self.engine_state.setObjectName("caseTitle")
        layout.insertWidget(1, self.engine_state)
        layout.addStretch(1)

        for widget in [self.port, self.context, self.threads, self.batch, self.ubatch, self.cpu_moe_layers, self.parallel_slots, self.mtp_draft_tokens]:
            widget.valueChanged.connect(self._update_command)
        for widget in [self.flash, self.cache_k, self.cache_v, self.reasoning, self.reasoning_effort, self.lazy_mode]:
            widget.currentIndexChanged.connect(self._update_command)
        self.gpu_layers.textChanged.connect(self._update_command)
        self.cpu_moe.toggled.connect(self._update_command)
        self.engram_path.textChanged.connect(self._update_command)
        self._managed = (self.threads, self.batch, self.ubatch, self.gpu_layers, self.flash,
                         self.cache_k, self.cache_v, self.cpu_moe, self.cpu_moe_layers,
                         self.parallel_slots, self.lazy_mode, self.mtp_draft_tokens,
                         self.reasoning, self.reasoning_effort)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(outer)
        return scroll

    @staticmethod
    def _double_spin(low: float, high: float, value: float, step: float) -> QDoubleSpinBox:
        widget = SafeDoubleSpinBox()
        widget.setRange(low, high)
        widget.setDecimals(3)
        widget.setSingleStep(step)
        widget.setValue(value)
        return widget

    def _backend(self):
        return self.backends[self.backend_combo.currentIndex()]

    def _writing_changed(self):
        mode = WritingMode(self.writing_mode.currentText() or WritingMode.DEFAULT)
        hint = mode.hint(self.max_tokens.value())
        self.writing_hint.setText("Next reply only. " + hint if hint else "")
        self.gen_form.setRowVisible(self.writing_hint, bool(hint))

    def _refresh_presets(self, select_name: str | None = None) -> None:
        self.preset_combo.blockSignals(True)
        self.preset_combo.clear()
        self._preset_paths = [None]
        self.preset_combo.addItem("Current settings")
        selected_index = 0
        for name, path in list_presets():
            self._preset_paths.append(path)
            self.preset_combo.addItem(name)
            if select_name and name == select_name:
                selected_index = self.preset_combo.count() - 1
        self.preset_combo.setCurrentIndex(selected_index)
        self.preset_combo.blockSignals(False)

    def _save_preset_as(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Clover preset", "Preset name:")
        if not ok or not name.strip():
            return
        try:
            path = save_preset(name.strip(), self._settings(), self._generation_settings())
            self._refresh_presets(select_name=name.strip())
            self.statusBar().showMessage(f"Preset saved: {path}")
        except Exception as exc:
            self.statusBar().showMessage(f"Could not save preset: {exc}")

    def _preset_selected(self, index: int) -> None:
        if index <= 0 or index >= len(self._preset_paths):
            return
        path = self._preset_paths[index]
        if path is None:
            return
        try:
            name, runtime, generation = load_preset(path)
            self._apply_runtime_settings(runtime)
            self._apply_generation_settings(generation)
            self.statusBar().showMessage(f"Preset loaded: {name}")
        except Exception as exc:
            self.statusBar().showMessage(f"Could not load preset: {exc}")

    def _apply_runtime_settings(self, settings: RuntimeSettings) -> None:
        self.port.setValue(settings.port)
        self.context.setValue(settings.context_size)
        self.threads.setValue(settings.threads)
        self.batch.setValue(settings.batch_size)
        self.ubatch.setValue(settings.ubatch_size)
        self.gpu_layers.setText(settings.gpu_layers)
        self.flash.setCurrentText(settings.flash_attention)
        self.cache_k.setCurrentText(settings.cache_type_k)
        self.cache_v.setCurrentText(settings.cache_type_v)
        self.cpu_moe.setChecked(settings.cpu_moe)
        self.cpu_moe_layers.setValue(settings.cpu_moe_layers)
        self.parallel_slots.setValue(settings.parallel_slots)
        self.engram_path.setText(settings.engram_path)
        self.lazy_mode.setCurrentText(settings.lazy_mode)
        self.mtp_draft_tokens.setValue(settings.mtp_draft_tokens)
        self.reasoning.setCurrentText(settings.reasoning.value)
        self.reasoning_effort.setCurrentText(settings.reasoning_effort)
        self._update_command()

    def _apply_generation_settings(self, settings: GenerationSettings) -> None:
        self.max_tokens.setValue(settings.max_tokens)
        self.temperature.setValue(settings.temperature)
        self.top_p.setValue(settings.top_p)
        self.top_k.setValue(settings.top_k)
        self.min_p.setValue(settings.min_p)
        self.repeat_penalty.setValue(settings.repeat_penalty)
        self.seed.setValue(settings.seed)

    def _backend_changed(self, *_args) -> None:
        backend = self._backend()
        override = getattr(backend, "executable_override", None) or ""
        self.backend_executable.blockSignals(True)
        self.backend_executable.setText(override)
        self.backend_executable.blockSignals(False)
        external = backend.external
        if self._active_backend_id != backend.id:
            if self._active_backend_id:
                self._connections[self._active_backend_id] = (self.port.value(), self.context.value())
            if self.practice:
                self.port.setValue(self.practice[1])
                self.context.setValue(8192)
            elif self._active_backend_id or external:
                port, window = self._connections.get(backend.id, (backend.default_port, backend.default_window))
                self.port.setValue(port)
                self.context.setValue(window)
            self.api_key.clear()
            self._active_backend_id = backend.id
            self.writing_mode.clear()
            self.writing_mode.addItems([mode.value for mode in WritingMode.available(backend.id)])
            self.gen_form.setRowVisible(self.writing_mode, not self.practice)
            self._writing_changed()
            self.connection_label.clear()
            self.connection_label.hide()

        self.model_library.setVisible(not external)
        form = self.engine_form
        for item in (*self._managed, self.preset_row, self.executable_row, self.engram_row):
            form.setRowVisible(item, not external)
        form.setRowVisible(self.backend_combo, not self.practice)
        form.setRowVisible(self.port, not self.practice)
        form.setRowVisible(self.api_key, external and not self.practice)
        form.setRowVisible(self.external_hint, external)
        form.setRowVisible(self.strata_effort, backend.id == "strata")
        form.labelForField(self.context).setText("Session tokens" if external else "Total context")
        self.context.setToolTip("Enter the actual per-session limit from the server console." if external
                                else "Requested context is divided across parallel slots for planning.")
        self.gen_form.setRowVisible(self.seed, backend.id in ("llama_cpp", "strata", "tandem"))
        self.gen_form.setRowVisible(self.top_k, backend.id in ("llama_cpp", "strata"))
        for item in (self.min_p, self.repeat_penalty):
            self.gen_form.setRowVisible(item, not external)
        self.gen_form.setRowVisible(self.auto_record, not self.practice)
        if self.practice:
            self.auto_record.setChecked(False)
            self.external_hint.setText("Temporary session. Try the Correction test above or open a disposable chat. No model is loaded.")
        else:
            self.external_hint.setText("Attach to one trusted local server. Enter tokens per active session from its console. "
                                       "This limit plans requests and does not reconfigure the engine.")
            if backend.id == "tandem":
                self.external_hint.setText("Use Start Tandem above for a new server. Connect attaches to a running server "
                                           "and leaves it running when you disconnect.")
        self.load_button.setText('Connect' if external else 'Load engine')
        self.unload_button.setText('Disconnect' if external else 'Unload')
        if external and not self.practice:
            self.engine_state.setText("● Disconnected")
            self.statusBar().showMessage("Start Tandem above or connect to a server you already started."
                                         if backend.id == "tandem" else "Confirm the server port and session size, then connect.")
        elif not external:
            self.engine_state.setText("● Stopped")
            self.statusBar().showMessage("Start Tandem above or select a GGUF in the library to load llama.cpp.")
        self._lock_connection(False)
        self._update_command()
        if not self.backend_text.toPlainText():
            self._refresh_backends()

    def _lock_connection(self, locked):
        self.tandem_button.setVisible(not self.practice and not locked)
        self.tandem_button.setEnabled(not locked and not self._generation_worker)
        for widget in (self.backend_combo, self.port, self.context, self.api_key, self.preset_combo,
                       self.save_preset_button, self.backend_executable, self.browse_executable,
                       self.engram_path, self.engram_browse, self.model_library, *self._managed):
            widget.setEnabled(not locked)
        if self.practice:
            self.port.setEnabled(False)
            self.api_key.setEnabled(False)

    def _enable_requests(self, available):
        enabled = bool(available and self._generation_worker is None and self._trial is None)
        for widget in (self.generate_button, self.preview_button, self.trial_button):
            widget.setEnabled(enabled)
        self.writing_mode.setEnabled(self._generation_worker is None and self._trial is None)

    def _backend_executable_changed(self, value: str) -> None:
        backend = self._backend()
        setter = getattr(backend, "set_executable_override", None)
        if setter:
            setter(value or None)
        self._update_command()

    def _choose_backend_executable(self) -> None:
        if getattr(self._backend(), "external", False): return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose inference backend executable",
            self.backend_executable.text() or str(Path.home()),
            "Executables (*.exe);;All files (*)",
        )
        if path:
            self.backend_executable.setText(path)
            self._refresh_backends()

    def _restore_settings(self) -> None:
        s = self.settings_store
        for backend in self.backends:
            if backend.external:
                self._connections[backend.id] = (
                    int(s.value(f"attach/{backend.id}/port", backend.default_port)),
                    int(s.value(f"attach/{backend.id}/window", backend.default_window)))
        self.model_root.setText(str(s.value("library/root", "")))
        self.backend_executable.setText(str(s.value("backend/llama_cpp/executable", "")))
        self.port.setValue(int(s.value("runtime/port", 8080)))
        self.context.setValue(int(s.value("runtime/context", 8192)))
        self.threads.setValue(int(s.value("runtime/threads", -1)))
        self.batch.setValue(int(s.value("runtime/batch", 2048)))
        self.ubatch.setValue(int(s.value("runtime/ubatch", 512)))
        self.gpu_layers.setText(str(s.value("runtime/gpu_layers", "auto")))
        self.flash.setCurrentText(str(s.value("runtime/flash", "auto")))
        self.cache_k.setCurrentText(str(s.value("runtime/cache_k", "f16")))
        self.cache_v.setCurrentText(str(s.value("runtime/cache_v", "f16")))
        self.cpu_moe.setChecked(str(s.value("runtime/cpu_moe", "false")).lower() == "true")
        self.cpu_moe_layers.setValue(int(s.value("runtime/cpu_moe_layers", 0)))
        self.parallel_slots.setValue(int(s.value("runtime/parallel_slots", 1)))
        self.engram_path.setText(str(s.value("runtime/engram_path", "")))
        self.lazy_mode.setCurrentText(str(s.value("runtime/lazy_mode", "")))
        self.mtp_draft_tokens.setValue(int(s.value("runtime/mtp_draft_tokens", 0)))
        self.reasoning.setCurrentText(str(s.value("runtime/reasoning", "auto")))
        self.reasoning_effort.setCurrentText(str(s.value("runtime/reasoning_effort", "default")))
        self.max_tokens.setValue(int(s.value("generation/max_tokens", 512)))
        self.temperature.setValue(float(s.value("generation/temperature", 0.7)))
        self.top_p.setValue(float(s.value("generation/top_p", 0.95)))
        self.top_k.setValue(int(s.value("generation/top_k", 40)))
        self.min_p.setValue(float(s.value("generation/min_p", 0.05)))
        self.repeat_penalty.setValue(float(s.value("generation/repeat_penalty", 1.0)))
        self.seed.setValue(int(s.value("generation/seed", -1)))
        self.auto_record.setChecked(str(s.value("history/auto_record", "true")).lower() == "true")

    def _save_settings(self) -> None:
        s = self.settings_store
        if self.practice:
            return
        self._connections[self._backend().id] = (self.port.value(), self.context.value())
        for backend_id, (port, window) in self._connections.items():
            if backend_id == "llama_cpp":
                s.setValue("runtime/port", port)
                s.setValue("runtime/context", window)
            else:
                s.setValue(f"attach/{backend_id}/port", port)
                s.setValue(f"attach/{backend_id}/window", window)
        s.setValue("ui/dark_mode", self.dark_mode)
        s.setValue("library/root", self.model_root.text().strip())
        s.setValue("backend/llama_cpp/executable", self.backends[0].executable_override or "")
        s.setValue("runtime/threads", self.threads.value())
        s.setValue("runtime/batch", self.batch.value())
        s.setValue("runtime/ubatch", self.ubatch.value())
        s.setValue("runtime/gpu_layers", self.gpu_layers.text().strip())
        s.setValue("runtime/flash", self.flash.currentText())
        s.setValue("runtime/cache_k", self.cache_k.currentText())
        s.setValue("runtime/cache_v", self.cache_v.currentText())
        s.setValue("runtime/cpu_moe", self.cpu_moe.isChecked())
        s.setValue("runtime/cpu_moe_layers", self.cpu_moe_layers.value())
        s.setValue("runtime/parallel_slots", self.parallel_slots.value())
        s.setValue("runtime/engram_path", self.engram_path.text())
        s.setValue("runtime/lazy_mode", self.lazy_mode.currentText())
        s.setValue("runtime/mtp_draft_tokens", self.mtp_draft_tokens.value())
        s.setValue("runtime/reasoning", self.reasoning.currentText())
        s.setValue("runtime/reasoning_effort", self.reasoning_effort.currentText())
        s.setValue("generation/max_tokens", self.max_tokens.value())
        s.setValue("generation/temperature", self.temperature.value())
        s.setValue("generation/top_p", self.top_p.value())
        s.setValue("generation/top_k", self.top_k.value())
        s.setValue("generation/min_p", self.min_p.value())
        s.setValue("generation/repeat_penalty", self.repeat_penalty.value())
        s.setValue("generation/seed", self.seed.value())
        s.setValue("history/auto_record", self.auto_record.isChecked())
        s.sync()

    def _choose_model_root(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose model directory", self.model_root.text() or str(Path.home()))
        if path:
            self.model_root.setText(path)
            self._scan()

    def _scan(self) -> None:
        path = self.model_root.text().strip()
        if not path:
            return
        self.models = scan_models(path)
        self.model_table.setRowCount(len(self.models))
        for row, model in enumerate(self.models):
            self.model_table.setItem(row, 0, QTableWidgetItem(model.name))
            self.model_table.setItem(row, 1, QTableWidgetItem(model.format.value))
            self.model_table.setItem(row, 2, QTableWidgetItem(f"{model.size_gib:.2f}"))
        self.statusBar().showMessage(f"Found {len(self.models)} model candidate(s).")
        if self.models:
            self.model_table.selectRow(0)
        else:
            self.model_detail.setText("No GGUF files or Hugging Face/Safetensors model folders found.")
            self.raw_command.clear()

    def _selected_model(self):
        rows = self.model_table.selectionModel().selectedRows()
        if not rows:
            return None
        row = rows[0].row()
        return self.models[row] if 0 <= row < len(self.models) else None

    def _settings(self) -> RuntimeSettings:
        return RuntimeSettings(
            context_size=self.context.value(),
            threads=self.threads.value(),
            batch_size=self.batch.value(),
            ubatch_size=self.ubatch.value(),
            gpu_layers=self.gpu_layers.text().strip() or "auto",
            flash_attention=self.flash.currentText(),
            cache_type_k=self.cache_k.currentText(),
            cache_type_v=self.cache_v.currentText(),
            cpu_moe=self.cpu_moe.isChecked(),
            cpu_moe_layers=self.cpu_moe_layers.value(),
            parallel_slots=self.parallel_slots.value(),
            engram_path=self.engram_path.text().strip(),
            lazy_mode=self.lazy_mode.currentText(),
            mtp_draft_tokens=self.mtp_draft_tokens.value(),
            reasoning=ReasoningMode(self.reasoning.currentText()),
            reasoning_effort=self.reasoning_effort.currentText(),
            port=self.port.value(),
        )

    def _generation_settings(self) -> GenerationSettings:
        return GenerationSettings(
            max_tokens=self.max_tokens.value(),
            temperature=self.temperature.value(),
            top_p=self.top_p.value(),
            top_k=self.top_k.value(),
            min_p=self.min_p.value(),
            repeat_penalty=self.repeat_penalty.value(),
            seed=self.seed.value(),
        )

    def _update_command(self, *_args) -> None:
        if self._loaded and isinstance(self._loaded[1], LaunchedTandem):
            self.raw_command.setPlainText(self._loaded[1].launch.spec().pretty())
            self.command_notes.setText("Started by Clover. One slot on loopback. See Engine Log for Tandem's runtime choices.")
            return
        if getattr(self._backend(), 'external', False):
            self.raw_command.setPlainText(f"Connect to http://127.0.0.1:{self.port.value()}/v1/models and /v1/chat/completions")
            self.command_notes.setText("Use Start Tandem to review a new launch." if self._backend().id == "tandem" and not self._loaded
                                       else "Connect uses the running server's settings.")
            return
        model = self._selected_model()
        if not model:
            self.raw_command.setPlainText("Select a model to preview the backend command.")
            self.command_notes.clear()
            return
        self.model_detail.setText(
            f"{model.path}\nArchitecture: {model.architecture or 'unknown'}"
            + (f" · Native context: {model.context_length}" if model.context_length else "")
        )
        backend = self._backend()
        if not backend.compatible(model):
            self.raw_command.setPlainText(f"{backend.display_name} does not support {model.format.value} in this adapter.")
            self.command_notes.clear()
            return
        spec = backend.build_launch_spec(model, self._settings())
        self.raw_command.setPlainText(spec.pretty())
        self.command_notes.setText("\n".join(spec.notes or []))

    def _open_tandem(self):
        if self.practice or self._loaded or self.engine.running or self._generation_worker or self._trial:
            return
        if self._backend().id == "tandem":
            port, window = self.port.value(), self.context.value()
        else:
            port, window = self._connections.get("tandem", (47831, 16384))
        dialog = TandemDialog(self, self.settings_store, port, window)
        try:
            action = dialog.exec()
            if action not in (1, TandemDialog.ATTACH):
                return
            self.backend_combo.setCurrentIndex(self.backend_combo.findData("tandem"))
            self.port.setValue(dialog.port.value())
            self.context.setValue(dialog.window.value())
            if action == TandemDialog.ATTACH:
                # A busy port grants no ownership. Never forward a key from a previous connection.
                self.api_key.clear()
                self._connect_external()
            elif dialog.launch and self._start_tandem(dialog.launch):
                dialog.remember_launch()
        finally:
            dialog.deleteLater()

    def _start_tandem(self, launch):
        if (self.practice or self._backend().id != "tandem" or self._loaded or self.engine.running
                or self._generation_worker or self._trial):
            return False
        try:
            model, settings, spec = launch.prepare()
            if not port_free(settings.port):
                raise ValueError(f"Port {settings.port} unavailable. Use Connect for a known running server.")
        except (OSError, RuntimeError, ValueError) as exc:
            self.engine_state.setText("● Could not start Tandem")
            self.statusBar().showMessage(str(exc))
            return False
        self.port.setValue(settings.port)
        self.context.setValue(settings.context_size)
        self.api_key.clear()
        self._client = OpenAICompatibleClient()
        return self._start_managed(model, LaunchedTandem(launch), settings, None, spec)

    def _tandem_controls(self, started):
        self.load_button.setVisible(not started)
        self.unload_button.setText("Stop Tandem" if started else "Disconnect")
        self.engine_form.setRowVisible(self.api_key, not started)
        self.external_hint.setText("Clover started this server. Stop Tandem or close Clover to release it."
                                   if started else "Use Start Tandem above for a new server. Connect leaves an existing server running.")

    def _load_engine(self) -> None:
        if self.engine.running or self._loaded is not None or self._generation_worker is not None:
            return
        if getattr(self._backend(), 'external', False):
            self._connect_external()
            return
        self._client = OpenAICompatibleClient()
        model = self._selected_model()
        backend = self._backend()
        if model is None:
            self.statusBar().showMessage("Select a model first.")
            return
        if not backend.compatible(model):
            self.statusBar().showMessage(f"{backend.display_name} cannot load this model format.")
            return
        probe = backend.probe()
        if not probe.available:
            self.statusBar().showMessage(f"{backend.display_name} is not installed or not discoverable. See the System tab.")
            return
        settings = self._settings()
        if not port_is_available(settings.host, settings.port):
            self.statusBar().showMessage(
                f"Cannot start {backend.display_name}: {settings.host}:{settings.port} is already in use. Choose another port."
            )
            self.engine_state.setText("● Port busy")
            return

        if settings.engram_path and not Path(settings.engram_path).is_file():
            self.statusBar().showMessage("External table file not found.")
            return
        spec = backend.build_launch_spec(model, settings)
        if spec.notes and (settings.engram_path or settings.lazy_mode or settings.mtp_draft_tokens or settings.cpu_moe_layers or settings.cpu_moe):
            if QMessageBox.question(self, "Review runtime flags", "\n".join(spec.notes) + "\nContinue with this command?") != QMessageBox.StandardButton.Yes:
                return
        self._start_managed(model, backend, settings, probe.version, spec)

    def _start_managed(self, model, backend, settings, version, spec):
        self.engine_log.clear()
        self.metrics_text.clear()
        self.engine_ready = False
        self.generate_button.setEnabled(False)
        self.load_button.setEnabled(False)
        self.unload_button.setEnabled(True)
        self.engine_state.setText("● Starting")
        self.run_stats.setText("Loading; no run yet")
        self.response_output.clear()
        self.reasoning_output.clear()
        try:
            self._health_epoch += 1
            self._loaded = (model, backend, settings, version)
            self.engine.start(spec)
        except Exception as exc:
            self._loaded = None
            self.engine_state.setText("● Start failed")
            self.load_button.setEnabled(True)
            self.unload_button.setEnabled(False)
            self.statusBar().showMessage(f"Could not start engine: {exc}")
            return False
        self._lock_connection(True)
        self._launch_time = time.monotonic()
        if isinstance(backend, LaunchedTandem):
            self._tandem_controls(True)
            self._update_command()
            self.connection_label.setText(f"Loading {model.name}   ·   PID {self.engine.pid}\nFollow startup in Engine Log.")
            self.connection_label.show()
            self._enable_requests(False)
        self._server_model = None
        self.health_timer.start()
        self.telemetry_timer.start()
        self.statusBar().showMessage(f"Starting {backend.display_name} (PID {self.engine.pid})…")
        return True

    def _connect_external(self):
        if self._loaded or self.engine.running or self._generation_worker or self._trial:
            return
        backend, settings = self._backend(), self._settings()
        client = OpenAICompatibleClient(self.api_key.text().strip())
        try:
            rows = client.model_rows(backend.health_url(settings))
            ids = list(dict.fromkeys(row["id"] for row in rows))
            if not ids: raise ValueError('No model advertised. Load a model in the external server first.')
            model_id = ids[0]
            if len(ids) > 1:
                model_id, ok = QInputDialog.getItem(self, 'Select server model', 'Advertised model ID:', ids, 0, False)
                if not ok: return
        except Exception as exc:
            self.statusBar().showMessage(f'Connection failed: {exc}')
            self.engine_state.setText('● Connection failed')
            return
        row = next(row for row in rows if row['id'] == model_id)
        context = next((row.get(k) for k in ('max_model_len','context_length','max_context_length') if type(row.get(k)) is int and row[k] > 0), None)
        if self.practice and model_id != 'practice-only':
            self.statusBar().showMessage("Practice endpoint unavailable.")
            return
        if context and settings.context_size > context:
            self._client = OpenAICompatibleClient()
            self.statusBar().showMessage(f"Advertised limit {context:,}. Check Session tokens and reconnect.")
            self.engine_state.setText("● Check session size")
            return
        self._client = client
        self.api_key.clear()
        self._health_epoch += 1
        self._server_model = model_id
        model = ModelRecord(model_id, Path('.'), ModelFormat.API, 0, context_length=context)
        cap = f"{context:,}" if context else "unknown"
        self.connection_label.setText(f"{model_id}\n{settings.context_size:,} session tokens  /  {cap} advertised")
        self.connection_label.show()
        self._loaded = (model, backend, settings, None)
        self.engine_ready = True
        self.engine_state.setText('● Connected')
        self.run_stats.setText('Connected; no run yet')
        self.response_output.clear()
        self.reasoning_output.clear()
        self.metrics_text.clear()
        self.load_button.setEnabled(False)
        self.unload_button.setEnabled(True)
        self._enable_requests(True)
        self._lock_connection(True)
        if self.practice:
            self.statusBar().showMessage("Practice only. Chats disappear on normal exit. Scripts do not measure model quality or speed.")
        else:
            self.telemetry_timer.start()
            self.statusBar().showMessage(f'Attached to {backend.display_name} on {settings.port}. Disconnect leaves the server running.')

    def _unload_engine(self) -> None:
        if self._trial or not self._loaded:
            return
        if self._generation_worker is not None:
            self._stop_generation()
            if isinstance(self._loaded[1], LaunchedTandem):
                self._stop_after_request = True
                self.unload_button.setEnabled(False)
                self.statusBar().showMessage("Cancelling this request and stopping the Tandem server started here.")
                return
            self.statusBar().showMessage(f"Stopping the request. Click {self.unload_button.text()} again once it finishes.")
            return
        external = bool(self._loaded and getattr(self._loaded[1], 'external', False))
        self._health_epoch += 1
        self.health_timer.stop()
        self.engine_state.setText('● Stopping')
        try:
            if not external: self.engine.stop()
        except Exception as exc:
            self.statusBar().showMessage(f'Engine stop failed: {exc}')
            self.unload_button.setEnabled(True)
            self.health_timer.start()
            return
        code = self.engine.returncode if not external else None
        self._loaded = None
        self.engine_ready = False
        self.generate_button.setEnabled(False)
        self.load_button.setEnabled(True)
        self.unload_button.setEnabled(False)
        self._lock_connection(False)
        self._enable_requests(False)
        self._server_model = None
        self.connection_label.clear()
        self.connection_label.hide()
        if self._backend().id == "tandem":
            self._tandem_controls(False)
        self._update_command()
        self.engine_state.setText('● Disconnected' if external else '● Unloaded')
        self.writing_mode.setCurrentIndex(0)
        self._client = OpenAICompatibleClient()
        self.api_key.clear()
        if not self.practice:
            self._refresh_live_telemetry()
            self.telemetry_timer.start()
        self.statusBar().showMessage('Disconnected. Server still running.' if external else f'Engine unloaded (exit {code}).')

    def _schedule_health_probe(self) -> None:
        if self._health_inflight or not self.engine.running or not self._loaded:
            return
        self._health_inflight = True
        url = self._loaded[1].health_url(self._loaded[2])
        epoch = self._health_epoch
        client, runtime, backend = self._client, self._loaded[2], self._loaded[1]
        alias = self._server_model
        pid = self.engine.pid
        def work():
            try:
                result = client.health(url)
            except Exception:
                result = HealthResult(None, 'offline')
            found = alias
            if result.http_status == 200 and result.state.lower() == "ok" and not found:
                try:
                    rows = client.model_rows(backend.base_url(runtime) + "/v1/models", timeout=1.5)
                    ids = {row["id"] for row in rows}
                    if isinstance(backend, LaunchedTandem):
                        if not pid or check_listener(pid, runtime.port) is False:
                            result = HealthResult(200, "blocked", "Port does not belong to the started Tandem process.")
                        elif ids and ids != {backend.launch.alias}:
                            result = HealthResult(200, "blocked", "Model ID mismatch. Check the alias in Engine Log.")
                        elif any(type(row.get(k)) is int and 0 < row[k] < runtime.context_size
                                 for row in rows for k in ("max_model_len", "context_length", "max_context_length")):
                            result = HealthResult(200, "blocked", "Advertised context is smaller than requested. Use fewer session tokens.")
                        elif ids:
                            found = backend.launch.alias
                    elif len(ids) == 1:
                        found = next(iter(ids))
                except Exception:
                    pass
            try:
                self.signals.health.emit((epoch, result, found))
            except RuntimeError:
                pass  # Window closed while discovery was pending.
        threading.Thread(target=work, name='clover-health', daemon=True).start()

    def _health_result(self, packet) -> None:
        epoch, result, alias = packet
        self._health_inflight = False
        if epoch != self._health_epoch or not self.engine.running or not self._loaded:
            return
        backend = self._loaded[1]
        tandem = isinstance(backend, LaunchedTandem)
        if result.http_status == 200 and result.state.lower() == 'ok' and alias:
            self._server_model = alias
            if tandem:
                self.connection_label.setText(f"{alias}   ·   {backend.launch.window:,} session tokens\n"
                                              f"Started here   /   PID {self.engine.pid}   /   Port {backend.launch.port}")
                if self.run_stats.text() == "Loading; no run yet":
                    self.run_stats.setText("Tandem ready   ·   No run yet")
            if not self.engine_ready:
                self.statusBar().showMessage(f"Ready. Model ID {alias}  /  {session_window(self._loaded[1], self._loaded[2]):,} tokens per slot.")
            self.engine_ready = True
            if self._generation_worker is None:
                self.engine_state.setText('● Tandem ready' if tandem else '● Ready')
        else:
            self.engine_ready = False
            if tandem:
                elapsed = int(time.monotonic() - self._launch_time)
                self._server_model = None
                if result.state == "blocked":
                    self.engine_state.setText("● Check launch settings")
                    self.connection_label.setText(result.detail + " Stop Tandem to change settings.")
                elif result.http_status in (401, 403):
                    self.engine_state.setText("● Authentication required")
                    self.connection_label.setText("Check Engine Log. To use a key, start your server separately and use Connect.")
                else:
                    state = "Verifying model ID" if result.http_status == 200 else "Waiting for Tandem"
                    self.engine_state.setText(f"● {state}   ·   {elapsed} s")
                    self.connection_label.setText(f"{backend.launch.alias}   /   PID {self.engine.pid}\n"
                                                  "See Engine Log for progress. Stop Tandem cancels startup.")
            elif result.http_status == 200 and not alias:
                self.engine_state.setText('● Waiting for one model ID on /v1/models')
            else:
                self.engine_state.setText('● Loading model…' if result.http_status == 503 else '● Waiting for server')
        self._enable_requests(self.engine_ready)

    def _clear_workspace(self):
        self.writing_mode.setCurrentIndex(0)
        for widget in (self.prompt, self.system_prompt, self.chat_transcript,
                       self.response_output, self.reasoning_output):
            widget.clear()
        self.run_stats.setText("No run yet")
        self._run_snapshot = None

    def _one_shot(self):
        if self._chat_id is not None:
            self._clear_workspace()
        self._chat_id = self._profile_id = None
        self._refresh_chat_view()

    def _refresh_chat_view(self):
        self.auto_record.setEnabled(self._chat_id is None)
        if self._chat_id is None:
            self.chat_status.setText("One-shot prompt (no chat history)")
            self.chat_transcript.hide()
            return
        profile = next((n for i,n,_,_ in self._chat_store.profiles() if i==self._profile_id), str(self._profile_id))
        chat = next((n for i,n in self._chat_store.chats(self._profile_id) if i==self._chat_id), str(self._chat_id))
        self.chat_status.setText(f"{profile} · {chat}")
        self.chat_transcript.setPlainText("\n\n".join(f"You: {u}\n\nAssistant: {a}" for u,a in self._chat_store.turns(self._chat_id)))
        self.chat_transcript.show()
        self.chat_transcript.moveCursor(self.chat_transcript.textCursor().MoveOperation.End)

    def _choose_chat(self):
        if self._generation_worker is not None: return
        try:
            before = (self._profile_id, self._chat_id)
            if self._chat_store is None:
                self._chat_store = ChatStore(self.practice[0] / 'chats.sqlite3' if self.practice else None)
            from .chat_dialog import ChatDialog
            dialog = ChatDialog(self._chat_store, self._profile_id, self._chat_id, self)
            result = dialog.exec()
            dialog.deleteLater()
            if result:
                self._profile_id, self._chat_id = dialog.selection()
            elif dialog.removed_selection or (self._profile_id is not None and self._chat_id not in {i for i,_ in self._chat_store.chats(self._profile_id)}):
                self._profile_id = self._chat_id = None
            if before != (self._profile_id, self._chat_id) or dialog.removed_selection:
                self._clear_workspace()
            self._refresh_chat_view()
            if dialog.retry_prompt is not None: self.prompt.setPlainText(dialog.retry_prompt)
        except Exception as exc:
            self.statusBar().showMessage(f"Chat manager: {exc}")

    def _experiment(self):
        if not self._loaded or not self.engine_ready or self._generation_worker or self._trial:
            return
        _, backend, runtime, _ = self._loaded
        try:
            plans = prepare_cases(backend, self._server_model, runtime, self._generation_settings(),
                                  self.strata_effort.currentText())
        except ValueError as exc:
            self.statusBar().showMessage(str(exc))
            return
        self._trial = CorrectionTrial(self, self._client, backend.chat_url(runtime), plans,
                                      backend.id, practice=bool(self.practice))
        self._enable_requests(False)
        try:
            self._trial.exec()
        finally:
            self._trial.deleteLater()
            self._trial = None
            self._enable_requests(self.engine_ready)

    def _preview(self):
        self._generate(review=True)

    def _generate(self, _checked=False, *, review=False):
        if not self.engine_ready or self._generation_worker or not self._loaded or self._trial:
            return
        model, backend, runtime, version = self._loaded
        user = self.prompt.toPlainText().strip()
        system = self.system_prompt.toPlainText()
        generation = self._generation_settings()
        pairs = ()
        try:
            if self._chat_id is not None:
                system, pairs = self._chat_store.context(self._chat_id, self._profile_id, system)
            plan = plan_request(backend, self._server_model, runtime, generation,
                                system, user, pairs, effort=self.strata_effort.currentText(),
                                writing=WritingMode(self.writing_mode.currentText()))
        except Exception as exc:
            self.statusBar().showMessage(str(exc))
            return
        save = self.auto_record.isChecked() and not self.practice and self._chat_id is None
        if review or plan.omitted:
            if self.practice:
                note = "Practice uses a local script and temporary data."
            elif self._chat_id is not None:
                note = "Only completed answers are saved to this chat."
            elif save:
                note = "Auto-save is on. A complete one-shot run includes input, reasoning and answer in plaintext."
            else:
                note = "One-shot saving is off."
            if pairs:
                note += " A fresh chat keeps the character, notes and draft without earlier replies."
            if plan.writing is not WritingMode.DEFAULT:
                note += f" Writing for this reply only · {plan.writing.value}."
                if plan.writing in (WritingMode.BRIEF, WritingMode.DIRECT):
                    note += " The server may ignore or reject this option."
            dialog = InputReview(self, plan, can_send=True, note=note)
            approved = dialog.exec()
            dialog.deleteLater()
            if approved == 2 and pairs:
                try:
                    self._chat_id = self._chat_store.new_chat(
                        self._profile_id, datetime.now().strftime("Fresh %Y-%m-%d %H:%M:%S"))
                    self.response_output.clear()
                    self.reasoning_output.clear()
                    self.run_stats.setText("Fresh chat. Original transcript preserved.")
                    self._refresh_chat_view()
                except Exception as exc:
                    self.statusBar().showMessage(f"Could not start a fresh chat. {exc}")
                    return
                self._preview()
                return
            if approved != 1 or not self.engine_ready or not self._loaded:
                return
        self._pending_chat = (self._chat_id, user) if self._chat_id is not None else None
        self._run_snapshot = (model, backend, runtime, version, generation, system, user, plan) if save else None
        for widget in (self.chat_button, self.one_shot_button, self.auto_record, self.max_tokens):
            widget.setEnabled(False)
        self.load_button.setEnabled(False)
        self.response_output.clear()
        self.reasoning_output.clear()
        self.run_stats.setText("Generating…")
        self.stop_button.setEnabled(True)
        self.engine_state.setText("● Generating")
        worker = GenerationWorker(self._client, backend.chat_url(runtime), plan.payload)
        worker.text_chunk.connect(self._append_response)
        worker.reasoning_chunk.connect(self._append_reasoning)
        worker.finished.connect(self._on_worker_exit)
        worker.finished.connect(worker.deleteLater)
        self._generation_worker = worker
        self._enable_requests(False)
        if not self.practice:
            self._reply_clock.start()
            self._wait_timer.start()
        worker.start()

    def _show_wait(self):
        if not self._wait_timer.isActive() or self._generation_worker is None:
            return
        phase = "Waiting for server" if self.reasoning_output.document().isEmpty() else "Thinking"
        self.run_stats.setText(f"{phase}   ·   {self._reply_clock.elapsed() / 1000:.1f} s waiting for answer text")

    def _stop_generation(self) -> None:
        worker = self._generation_worker
        if worker is not None:
            self._wait_timer.stop()
            worker.cancel()
            self.stop_button.setEnabled(False)
            self.run_stats.setText("Stopping…")

    def _append_chunk(self, target, chunk):
        if not self._generation_worker or self.sender() is not self._generation_worker or self._generation_worker.stop_event.is_set():
            return
        cursor = target.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(chunk)
        target.setTextCursor(cursor)
        target.ensureCursorVisible()
        if target is self.response_output and chunk.strip() and self._wait_timer.isActive():
            self._wait_timer.stop()
            self.run_stats.setText(f"Answer streaming   ·   First text after {self._reply_clock.elapsed() / 1000:.1f} s")

    def _append_response(self, chunk):
        self._append_chunk(self.response_output, chunk)

    def _append_reasoning(self, chunk):
        self._append_chunk(self.reasoning_output, chunk)

    def _on_worker_exit(self):
        self._wait_timer.stop()
        writing = WritingMode(self.writing_mode.currentText())
        report, error = self._generation_worker.outcome()
        self._generation_worker = None
        pending, self._pending_chat = self._pending_chat, None
        snapshot, self._run_snapshot = self._run_snapshot, None
        for widget in (self.chat_button, self.one_shot_button, self.auto_record, self.max_tokens):
            widget.setEnabled(True)
        self.auto_record.setEnabled(self._chat_id is None)
        self.stop_button.setEnabled(False)
        self._enable_requests(self.engine_ready)
        self.load_button.setEnabled(self._loaded is None)
        self.tandem_button.setEnabled(self._loaded is None)
        if self._stop_after_request:
            self._stop_after_request = False
            self.run_stats.setText("Cancelled   /   Draft only. Nothing saved.")
            self._unload_engine()
            return
        if self._loaded and self.engine_ready:
            active = self._loaded[1]
            state = "Connected" if active.external else ("Tandem ready" if isinstance(active, LaunchedTandem) else "Ready")
            self.engine_state.setText("● " + state)
        if error:
            tip = (" If the server rejected this option, select Prompt only and retry."
                   if writing in (WritingMode.BRIEF, WritingMode.DIRECT) else "")
            self.run_stats.setText("Draft only   /   " + error + tip)
            self.statusBar().showMessage("Request failed. Nothing saved. Your prompt is available for retry.")
            return
        if not report.answer_complete:
            stats = timing_summary(report) if not self.practice and report.stop_reason in ("length", "cancelled") else ""
            self.run_stats.setText(incomplete_reason(report) + "   /   Draft only. Nothing saved. " + stats)
            self.statusBar().showMessage("Prompt kept for retry. Check the model ID or reply limit if needed.")
            return
        self.writing_mode.setCurrentIndex(0)
        prefix = writing.value + "   ·   "
        if writing is WritingMode.DIRECT and (self.reasoning_output.toPlainText().strip() or report.reasoning_tokens):
            prefix = "Write now requested. The server still returned thinking.   ·   "
        if (writing is WritingMode.BRIEF and report.reasoning_tokens is not None
                and report.reasoning_tokens > writing.allowance(self.max_tokens.value())):
            prefix = "Brief plan requested. The server reported more thinking tokens than requested.   ·   "
        self.run_stats.setText("Practice   /   Scripted reply" if self.practice else prefix + timing_summary(report))
        self.statusBar().showMessage("Practice complete. Temporary chats disappear on normal exit." if self.practice else "Complete.")
        if pending:
            cid, user = pending
            try:
                self._chat_store.append(cid, user, self.response_output.toPlainText())
                self._refresh_chat_view()
                if self.prompt.toPlainText().strip() == user:
                    self.prompt.clear()
            except Exception as exc:
                self.statusBar().showMessage(f"Chat not saved. {exc}")
        elif snapshot:
            self._save_current_run(report, snapshot)
        if self._loaded and self._loaded[1].id == "llama_cpp":
            self._refresh_metrics_async()

    def _save_current_run(self, report, snapshot):
        model, backend, runtime, version, generation, system, prompt, plan = snapshot
        try:
            record = build_run_record(
                model=model, backend_id=backend.id, backend_name=backend.display_name,
                backend_version=version, runtime=runtime, generation=generation,
                system_prompt=system.strip(), prompt=prompt, response=self.response_output.toPlainText(),
                reasoning=self.reasoning_output.toPlainText(), report=report,
                hardware=probe_hardware(), gpu_samples=sample_nvidia(),
            )
            record['clover_version'] = __version__
            record["writing_mode"] = plan.writing.value
            record["input"]["messages"] = plan.payload["messages"]
            record["input"]["model_id"] = plan.payload["model"]
            record["budget"] = dict(session_tokens=plan.window, estimated_input=plan.prompt_tokens,
                                    reserve=plan.margin, reply=generation.max_tokens)
            record["generation"] = {k:v for k, v in plan.payload.items()
                                    if k not in ("messages", "model", "stream", "stream_options")}
            if isinstance(backend, LaunchedTandem):
                record['runtime'] = backend.launch.summary()
                record['model']['path'] = None
                record['model']['filename'] = model.path.name
            elif backend.external:
                record['runtime'] = dict(port=runtime.port, host=runtime.host, ownership='external',
                                         actual_runtime_settings=None, advertised_context=model.context_length,
                                         user_session_tokens=plan.window)
                record['model']['path'] = None
                record['model']['size_bytes'] = None
            path = save_run_record(record)
            self.statusBar().showMessage(f"Run saved: {path}")
        except Exception as exc:
            self.statusBar().showMessage(f"Run completed, but lab record could not be saved: {exc}")

    def _refresh_metrics_async(self) -> None:
        url = self._loaded[1].metrics_url(self._loaded[2]) if self._loaded else self._backend().metrics_url(self._settings())

        def work() -> None:
            try:
                raw = self._client.fetch_text(url)
                summary = llama_summary(parse_prometheus(raw))
                lines = [f"{key}: {value:g}" for key, value in summary.items()]
                text = "\n".join(lines) if lines else raw[:4000]
            except Exception as exc:
                text = f"Metrics unavailable: {exc}"
            self.signals.engine_log.emit(f"[metrics]\n{text}")
            self.signals.metrics.emit(text)

        threading.Thread(target=work, name="clover-metrics", daemon=True).start()

    def _set_metrics_text(self, text: str) -> None:
        self.metrics_text.setPlainText(text)

    def _refresh_live_telemetry(self) -> None:
        samples = sample_nvidia()
        if not samples:
            self.live_telemetry.setText("GPU telemetry unavailable")
            return
        gpu = samples[0]
        pieces = []
        if gpu.utilization_gpu_percent is not None:
            pieces.append(f"GPU {gpu.utilization_gpu_percent:.0f}%")
        if gpu.memory_used_mib is not None and gpu.memory_total_mib is not None:
            pieces.append(f"VRAM {gpu.memory_used_mib / 1024:.1f}/{gpu.memory_total_mib / 1024:.1f} GiB")
        if gpu.power_draw_watts is not None:
            pieces.append(f"{gpu.power_draw_watts:.0f} W")
        self.live_telemetry.setText(" · ".join(pieces) or "GPU telemetry active")

    def _append_engine_log(self, line: str) -> None:
        self.engine_log.appendPlainText(line)

    def _engine_exited(self, code: int) -> None:
        if self.engine.running or not self._loaded or getattr(self._loaded[1], 'external', False): return
        tandem = isinstance(self._loaded[1], LaunchedTandem)
        self._loaded = None
        self._health_epoch += 1
        self._stop_generation()
        self.writing_mode.setCurrentIndex(0)
        if self._trial:
            self._trial.engine_lost()
        self._lock_connection(False)
        self._enable_requests(False)
        self._server_model = None
        self.engine_ready = False
        self.health_timer.stop()
        self.telemetry_timer.stop()
        self.generate_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.load_button.setEnabled(True)
        self.unload_button.setEnabled(False)
        if tandem:
            self._tandem_controls(False)
            self.connection_label.clear()
            self.connection_label.hide()
            self._update_command()
            self.engine_state.setText(f"● Tandem exited (code {code})")
            self.statusBar().showMessage("See Engine Log for the last messages. Start Tandem to retry.")
            return
        self.engine_state.setText(f"● Engine exited (code {code})")
        self.statusBar().showMessage(f"Inference engine exited with code {code}.")

    def _export_diagnostics(self) -> None:
        if self.practice:
            return
        stamp = __import__("datetime").datetime.now().strftime("%Y%m%d-%H%M%S")
        suggested = str(Path.home() / f"clover-support-{stamp}.zip")
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Clover diagnostics",
            suggested,
            "ZIP archive (*.zip)",
        )
        if not path:
            return
        try:
            bundle = export_support_bundle(
                path,
                backends=self.backends,
                engine_log="(Raw engine log excluded because it may contain prompt text.)",
                raw_command=("(Local Tandem file paths omitted)" if self._backend().id == "tandem"
                             else self.raw_command.toPlainText()),
                runtime_settings=(self._loaded[1].launch.summary()
                                  if self._loaded and isinstance(self._loaded[1], LaunchedTandem) else self._settings()),
                generation_settings=self._generation_settings(),
                selected_model=None if self._backend().external else self._selected_model(),
            )
            self.statusBar().showMessage(f"Diagnostics exported: {bundle}")
        except Exception as exc:
            self.statusBar().showMessage(f"Could not export diagnostics: {exc}")

    def _refresh_hardware(self) -> None:
        hw = probe_hardware()
        lines = [
            f"OS: {hw.os_name}",
            f"CPU: {hw.cpu}",
            f"Logical CPUs: {hw.logical_cpus or 'unknown'}",
            f"RAM: {hw.ram_total_gib:.1f} GiB" if hw.ram_total_gib is not None else "RAM: unknown",
        ]
        if hw.gpus:
            for i, gpu in enumerate(hw.gpus):
                mem = f"{gpu.memory_free_mib}/{gpu.memory_total_mib} MiB free" if gpu.memory_total_mib is not None else "memory unknown"
                lines.append(f"GPU {i}: {gpu.name} · {mem} · driver {gpu.driver or 'unknown'}")
        else:
            lines.append("NVIDIA GPU: not detected through nvidia-smi")
        self.hardware_text.setPlainText("\n".join(lines))

    def _refresh_backends(self) -> None:
        lines = []
        for backend in self.backends:
            probe = backend.probe()
            state = "ATTACH ONLY" if backend.external else ("READY" if probe.available else "NOT FOUND")
            if backend.id == "tandem":
                state = "START OR CONNECT"
            detail = probe.version or probe.detail
            lines.append(f"{backend.display_name}: {state}" + (f"\n  {detail}" if detail else ""))
        self.backend_text.setPlainText("\n\n".join(lines))

    def _toggle_theme(self) -> None:
        self.dark_mode = not self.dark_mode
        self.theme_button.setText("☀ Soft Daylight" if self.dark_mode else "🌙 Easy on the Eyes")
        self._apply_theme()

    def _apply_theme(self) -> None:
        theme = "dark.qss" if self.dark_mode else "light.qss"
        path = Path(__file__).resolve().parent.parent / "themes" / theme
        QApplication.instance().setStyleSheet(path.read_text(encoding="utf-8"))

    def closeEvent(self, event) -> None:
        if self._trial is not None and self._trial.worker is not None:
            self._trial.reject()
            event.ignore()
            return
        try:
            self._save_settings()
            self._stop_generation()
            self.health_timer.stop()
            self.telemetry_timer.stop()
            self._health_epoch += 1
            if self.engine.running:
                self.engine.stop(grace_seconds=2.0)
            if self._generation_worker is not None and not self._generation_worker.wait(3000):
                event.ignore()
                self.statusBar().showMessage("Waiting for generation thread to stop; close again shortly.")
                return
        except Exception as exc:
            self.statusBar().showMessage(str(exc))
            event.ignore()
            return
        event.accept()


def run_app(practice=None) -> int:
    app = QApplication([])
    app.setApplicationName("Clover Lab")
    window = CloverMainWindow(practice=practice)
    window.show()
    return app.exec()
