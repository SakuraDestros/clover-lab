"""A launch request is separate from the registry's attach-only Tandem adapter."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import socket

from .base import LaunchSpec
from .external import TandemBackend
from clover_lab.core.models import ModelFormat, ModelRecord, RuntimeSettings

DEFAULT_EXE = r"C:\Tandem\build\bin\tandem-server.exe"
PROFILES = {
    # name -> default model ID, cache margin in MiB (zero leaves the server default)
    "Qwen4 standard": ("qwen4-standard", 4096),
    "Inkling 2 Mini": ("inkling-mini", 0),
    "Muse Glimmer 1.5": ("glimmer-15", 0),
    "Ministral 3 14B": ("ministral-14b", 0),
    "Gemma 4 26B A4B": ("gemma4-26b", 0),
    "Custom GGUF": ("custom-local", 0),
}
HOST = "127.0.0.1"


def default_executable() -> str:
    path = Path(DEFAULT_EXE)
    if os.name == "nt" and not path.is_file():
        release = path.parent / "Release" / path.name
        if release.is_file():
            return str(release)
    return DEFAULT_EXE if os.name == "nt" else ""


def port_free(port: int) -> bool:
    """A bind test only. Never probe an unknown listener or try to evict it."""
    if type(port) is not int or not 1024 <= port <= 65535:
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


def check_listener(pid: int, port: int) -> bool | None:
    """A confirmed mismatch blocks discovery. Some platforms restrict socket inspection."""
    import psutil
    try:
        proc = psutil.Process(pid)
        get_connections = getattr(proc, "net_connections", None) or proc.connections
        return any(c.status == psutil.CONN_LISTEN and c.laddr and
                   c.laddr.port == port and c.laddr.ip == HOST
                   for c in get_connections(kind="tcp4"))
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, OSError, NotImplementedError, AttributeError):
        return None


def _local_file(raw: str, label: str) -> Path:
    if not raw or any(ord(c) < 32 for c in raw):
        raise ValueError(f"Choose the {label}.")
    path = Path(raw)
    if not path.is_absolute() or raw.startswith(("//", "\\\\")):
        raise ValueError(f"Choose an absolute local path for the {label}.")
    if not path.is_file():
        raise ValueError(f"Cannot find the {label}. Use Browse to select it again.")
    path = path.resolve(strict=True)
    if str(path).startswith(("//", "\\\\")):
        raise ValueError(f"Choose a local {label}.")
    return path


def _model(raw: str, alias: str) -> ModelRecord:
    path = _local_file(raw, "main GGUF")
    if path.suffix.lower() != ".gguf" or re.search(
            r"(?:^|[-_. ])(mmproj|mtp|engram|projector)(?:[-_. ]|$)", path.name, re.I):
        raise ValueError("Choose the main GGUF. Projectors and draft files are auxiliary files.")
    shard = re.fullmatch(r"(.+)-(\d{5})-of-(\d{5})(\.gguf)", path.name, re.I)
    parts = [path]
    if shard:
        stem, first, total, suffix = shard.groups()
        if first != "00001" or not 1 <= int(total) <= 256:
            raise ValueError("Select part 00001 of a complete split GGUF set.")
        parts = [path.with_name(f"{stem}-{i:05d}-of-{total}{suffix}") for i in range(1, int(total)+1)]
    size = 0
    for i, part in enumerate(parts, 1):
        if not part.is_file():
            raise ValueError(f"Missing GGUF part {i:05d} of {len(parts):05d}. Keep all parts together.")
        with part.open("rb") as f:
            header = f.read(24)
        if len(header) < 24 or header[:4] != b"GGUF" or int.from_bytes(header[4:8], "little") not in (2, 3):
            raise ValueError(f"Invalid GGUF header in part {i}. Check the file and download.")
        size += part.stat().st_size
    return ModelRecord(alias, path, ModelFormat.GGUF, size, metadata={"shards": len(parts)})


@dataclass(frozen=True)
class TandemLaunch:
    executable: str
    model: str
    alias: str = "qwen4-standard"
    port: int = 47831
    window: int = 16384
    margin: int = 4096
    profile: str = "Qwen4 standard"

    def spec(self) -> LaunchSpec:
        # Preview is pure. Paths are checked against the filesystem only on Start.
        if self.profile not in PROFILES:
            raise ValueError("Select a launch profile.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", self.alias):
            raise ValueError("Use a model ID starting with a letter or digit. Use letters, digits, dots, dashes or underscores.")
        if type(self.port) is not int or not 1024 <= self.port <= 65535:
            raise ValueError("Choose a port between 1024 and 65535.")
        if type(self.window) is not int or not 512 <= self.window <= 262144:
            raise ValueError("Choose 512 to 262,144 session tokens.")
        if type(self.margin) is not int or not 0 <= self.margin <= 131072:
            raise ValueError("Check the expert cache margin.")
        if not self.executable or not self.model:
            raise ValueError("Choose tandem-server.exe and the main GGUF or its first part.")
        args = [self.executable, "-m", self.model, "--alias", self.alias, "--host", HOST,
                "--port", str(self.port), "-c", str(self.window), "-np", "1"]
        if self.margin:
            args.extend(["--moe-cache-margin-mib", str(self.margin)])
        return LaunchSpec(args, cwd=str(Path(self.executable).parent))

    def prepare(self):
        spec = self.spec()
        exe = _local_file(self.executable, "Tandem executable")
        if (exe.name.lower() not in ("tandem-server.exe", "tandem-server")
                or (os.name == "nt" and exe.name.lower() != "tandem-server.exe")
                or Path(self.executable).name.lower() != exe.name.lower()):
            raise ValueError("Select tandem-server.exe from your trusted Tandem installation.")
        if os.name != "nt" and not os.access(exe, os.X_OK):
            raise ValueError("The Tandem server file is not executable.")
        model = _model(self.model, self.alias)
        if Path(self.executable) != exe or Path(self.model) != model.path:
            raise ValueError("Choose the files directly so the preview shows the paths that will run.")
        runtime = RuntimeSettings(port=self.port, host=HOST, context_size=self.window, parallel_slots=1)
        return model, runtime, spec

    def summary(self) -> dict:
        # Include settings Clover actually requested, never an API key or a local path.
        return dict(ownership="clover", profile=self.profile, host=HOST, port=self.port,
                    alias=self.alias, requested_session_tokens=self.window, parallel_slots=1,
                    requested_cache_margin_mib=self.margin or None, actual_runtime_settings=None)


class LaunchedTandem(TandemBackend):
    """Only a managed connection holds this adapter. Preserve all Tandem request options."""
    external = False
    display_name = "Tandem (started here)"

    def __init__(self, launch: TandemLaunch):
        self.launch = launch

    def health_url(self, settings):
        return self.base_url(settings) + "/health"

    def build_launch_spec(self, model, settings):
        return self.launch.spec()
