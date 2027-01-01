from __future__ import annotations

import os
import subprocess
import threading
from collections import deque
from typing import Callable

from clover_lab.backends.base import LaunchSpec


class EngineProcess:
    """Own exactly one inference-engine process and a bounded in-memory log tail."""

    def __init__(
        self,
        on_log: Callable[[str], None] | None = None,
        on_exit: Callable[[int], None] | None = None,
        log_limit: int = 4000,
    ) -> None:
        self._process: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._lock = threading.RLock()
        self._log = deque(maxlen=log_limit)
        self._on_log = on_log
        self._on_exit = on_exit

    @property
    def running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    @property
    def pid(self) -> int | None:
        with self._lock:
            return self._process.pid if self._process and self._process.poll() is None else None

    @property
    def returncode(self) -> int | None:
        with self._lock:
            return self._process.poll() if self._process else None

    def log_text(self) -> str:
        with self._lock:
            return "".join(self._log)

    def start(self, spec: LaunchSpec) -> None:
        with self._lock:
            if self.running:
                raise RuntimeError("An inference engine is already running")

            kwargs: dict = {
                "cwd": spec.cwd,
                "stdout": subprocess.PIPE,
                "stderr": subprocess.STDOUT,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "bufsize": 1,
            }
            if os.name == "nt":
                # Keep Clover as the visible app rather than opening a second console window.
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            self._log.clear()
            self._process = subprocess.Popen(spec.argv, **kwargs)
            self._reader = threading.Thread(target=self._read_output, args=(self._process,), name="clover-engine-log", daemon=True)
            self._reader.start()

    def _read_output(self, proc) -> None:
        try:
            if proc.stdout is not None:
                with proc.stdout:
                    for line in iter(lambda: proc.stdout.readline(8192), ""):
                        with self._lock:
                            if self._process is not proc: return
                            self._log.append(line)
                        if self._on_log:
                            try:
                                self._on_log(line.rstrip("\r\n"))
                            except RuntimeError:
                                pass  # The desktop may already be closing.
        finally:
            code = proc.wait()
            with self._lock:
                current = self._process is proc
            if current and self._on_exit:
                try:
                    self._on_exit(code)
                except RuntimeError:
                    pass

    def stop(self, grace_seconds: float = 5.0) -> None:
        with self._lock:
            proc = self._process
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=grace_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)

    def clear_finished(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is not None:
                self._process = None
                self._reader = None
