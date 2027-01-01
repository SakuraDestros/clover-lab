"""Review a local Tandem launch before creating a process."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
)

from clover_lab.backends.tandem import TandemLaunch, PROFILES, default_executable, port_free


class Number(QSpinBox):
    def __init__(self, low, high, value, step=1):
        super().__init__()
        self.setRange(low, high)
        self.setSingleStep(step)
        self.setValue(value)

    def wheelEvent(self, event):
        event.ignore()


class Profile(QComboBox):
    def wheelEvent(self, event):
        event.ignore()


def label(text, style=None):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    if style:
        item.setObjectName(style)
    return item


def button(text, fn):
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    widget.clicked.connect(fn)
    return widget


class TandemDialog(QDialog):
    ATTACH = 2

    def __init__(self, parent, settings, port, window):
        super().__init__(parent)
        self.setWindowTitle("Clover Lab  /  Start Tandem")
        self.resize(730, 570)
        self.settings = settings
        self._last_profile = None
        self._drafts = {}
        self.launch = None
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(10)
        root.addWidget(label("Start Tandem", "heading"))
        root.addWidget(label("Local only   /   127.0.0.1     •     One slot     •     No server key", "caseTitle"))
        self.notice = label("", "notice")
        root.addWidget(self.notice)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 3)
        grid.setColumnStretch(3, 2)
        self.profile = Profile()
        self.profile.addItems(list(PROFILES))
        self.profile.setCurrentText(str(settings.value("tandem/profile", "Qwen4 standard")))
        self.alias = QLineEdit()
        self.exe = QLineEdit(str(settings.value("tandem/exe", default_executable())))
        self.exe.setPlaceholderText("Choose tandem-server.exe")
        self.model = QLineEdit()
        self.model.setPlaceholderText("Main GGUF or part 00001")
        self.port = Number(1024, 65535, port)
        self.window = Number(512, 262144, window, 1024)
        self.margin = Number(0, 131072, 0, 256)
        self.margin.setSuffix(" MiB")
        self.margin.setSpecialValueText("Server default")
        self.margin.setToolTip("Expert cache memory margin. Zero omits the flag. "
                               "This value is separate from the reply token limit.")
        def field(row, col, name, widget, span=1):
            title = label(name)
            title.setBuddy(widget)
            widget.setAccessibleName(name)
            grid.addWidget(title, row, col)
            grid.addWidget(widget, row, col+1, 1, span)
        field(0, 0, "Profile", self.profile)
        field(0, 2, "Model ID", self.alias)
        field(1, 0, "Server", self.exe, 2)
        field(2, 0, "Model", self.model, 2)
        grid.addWidget(button("Choose server…", lambda: self.browse(True)), 1, 3)
        grid.addWidget(button("Choose GGUF…", lambda: self.browse(False)), 2, 3)
        field(3, 0, "Server port", self.port)
        field(3, 2, "Session tokens", self.window)
        field(4, 0, "Cache margin", self.margin)
        self.remember = QCheckBox("Remember files on this PC")
        self.remember.setChecked(str(settings.value("tandem/remember", "true")).lower() == "true")
        self.remember.setToolTip("Remember paths, model ID and cache margin per profile in local preferences. "
                                 "Starting with this off clears saved launcher profiles.")
        grid.addWidget(self.remember, 4, 2, 1, 2)
        root.addLayout(grid)
        root.addWidget(label("Launch command", "caseTitle"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Launch command")
        self.preview.setMinimumHeight(85)
        self.preview.setMaximumHeight(150)
        root.addWidget(self.preview, 1)
        self.status = label("", "stats")
        root.addWidget(self.status)
        row = QHBoxLayout()
        self.connect_button = button("Connect existing", lambda: self.done(self.ATTACH))
        self.connect_button.setToolTip("Connect to the server already listening on this port. Clover leaves it running.")
        row.addWidget(self.connect_button)
        row.addStretch(1)
        row.addWidget(button("Cancel", self.reject))
        self.start = button("Start and connect", self._start)
        self.start.setObjectName("primary")
        row.addWidget(self.start)
        root.addLayout(row)
        self.recheck = QTimer(self)
        self.recheck.setInterval(1200)
        self.recheck.timeout.connect(self._port_check)
        self.profile.currentTextChanged.connect(self._profile_changed)
        for edit in (self.alias, self.exe, self.model):
            edit.textChanged.connect(self._preview)
        for spin in (self.port, self.window, self.margin):
            spin.valueChanged.connect(self._preview)
        self._profile_changed(self.profile.currentText())

    def _profile_changed(self, name):
        if self._last_profile:
            self._drafts[self._last_profile] = (self.alias.text(), self.model.text(), self.margin.value())
        alias, margin = PROFILES[name]
        key = "tandem/models/" + alias + "/"
        if name in self._drafts:
            alias, model, margin = self._drafts[name]
        else:
            model = str(self.settings.value(key+"file", ""))
            alias = str(self.settings.value(key+"alias", alias))
            try:
                margin = int(self.settings.value(key+"margin", margin))
            except (TypeError, ValueError):
                pass
        self._last_profile = name
        self.alias.setText(alias)
        self.model.setText(model)
        self.margin.setValue(margin)
        self._preview()

    def browse(self, server):
        target = self.exe if server else self.model
        prompt = "Choose a trusted Tandem server" if server else "Choose the main GGUF or the first part"
        pattern = "Tandem server (tandem-server.exe tandem-server);;Executables (*.exe)" if server else "GGUF (*.gguf *.GGUF)"
        name, _ = QFileDialog.getOpenFileName(self, prompt, target.text() or str(Path.home()), pattern)
        if name:
            target.setText(str(Path(name)))

    def request(self):
        return TandemLaunch(self.exe.text().strip(), self.model.text().strip(),
                            self.alias.text().strip(), self.port.value(), self.window.value(),
                            self.margin.value(), self.profile.currentText())

    def _preview(self, *_):
        try:
            command = self.request().spec().pretty()
        except ValueError as exc:
            command = str(exc)
        self.preview.setPlainText(command)
        self._port_check()

    def _port_check(self):
        free = port_free(self.port.value())
        self.connect_button.setVisible(not free)
        self.start.setEnabled(free)
        if free:
            self.recheck.stop()
            self.notice.setText("Choose a trusted server and its model. Clover connects when the model is ready "
                                "and stops this server when you close Clover.")
            self.status.setText("The model ID is a label you choose. Check the GGUF matches your profile.")
        else:
            if not self.recheck.isActive():
                self.recheck.start()
            self.notice.setText("Connect existing uses only the port and session size below. "
                                "The running server keeps its own model and stays open when you close Clover.")
            self.status.setText(f"Port {self.port.value()} is busy or unavailable. Only connect if you recognize "
                                "the server. Otherwise change the port or stop the other server first.")
        return free

    def _start(self):
        if not self._port_check():
            return
        launch = self.request()
        try:
            launch.prepare()
        except (ValueError, OSError, RuntimeError) as exc:
            self.status.setText(str(exc))
            return
        self.launch = launch
        self.accept()

    def remember_launch(self):
        """Called only after a successful process creation, never on Cancel or Connect."""
        s = self.settings
        if self.remember.isChecked():
            launch = self.launch
            s.setValue("tandem/profile", launch.profile)
            s.setValue("tandem/exe", launch.executable)
            key = "tandem/models/" + PROFILES[launch.profile][0] + "/"
            s.setValue(key+"file", launch.model)
            s.setValue(key+"alias", launch.alias)
            s.setValue(key+"margin", launch.margin)
        else:
            s.remove("tandem")
        s.setValue("tandem/remember", self.remember.isChecked())
        s.sync()
