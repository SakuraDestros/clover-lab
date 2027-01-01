"""Start the extracted build with this folder's sources and the installed Qt packages."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
VERSION = "0.0.8rc2"


def use_local_source():
    # The original virtual environment may contain an editable install of 0.0.6.
    # Select the extracted code first for every path, including the isolated test process.
    os.chdir(ROOT)
    sys.path.insert(0, str(SRC))
    import clover_lab
    from clover_lab.core import http_api, stream_connection, writing
    from clover_lab.backends import tandem
    expected = (SRC / "clover_lab").resolve()
    for module in (clover_lab, http_api, stream_connection, writing, tandem):
        if not Path(module.__file__).resolve().is_relative_to(expected):
            raise RuntimeError("Wrong Clover source selected. Extract the entire ZIP again.")
    if clover_lab.__version__ != VERSION:
        raise RuntimeError("Mixed Clover versions. Use a new folder for this build.")


def checks():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ.pop("PYTEST_ADDOPTS", None)
    os.environ.pop("PYTEST_PLUGINS", None)
    import pytest
    import PySide6
    from PySide6 import QtWidgets  # fail visibly if the desktop dependency is missing
    print(f"Clover {VERSION}   {platform.system()}   Python {platform.python_version()}   Qt bindings {PySide6.__version__}")
    return pytest.main(["-q", "--tb=short", "-p", "no:cacheprovider", "tests"])


def check_and_report():
    print("[1/3] Running the full self-tests, including both Stop and retry cases.")
    print("      Please wait for the summary. No model is being loaded.", flush=True)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-u", "-X", "utf8", str(Path(__file__).resolve()), "_checks"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=ROOT,
        encoding="utf-8", errors="replace",
    )
    summary = result.stdout
    for private, replacement in ((str(ROOT), "<clover>"), (str(Path.home()), "<home>")):
        summary = summary.replace(private, replacement).replace(private.replace("\\", "/"), replacement)
    print(summary, flush=True)
    try:
        (ROOT / "CHECK_RESULTS.txt").write_text(summary, encoding="utf-8")
    except OSError:
        print("Could not write the optional local test log. The result is shown above.")
    if result.returncode:
        print("Tests did not finish successfully. Practice has not started.")
        return result.returncode
    print("[2/3] Running Clover Doctor.", flush=True)
    from clover_lab.backends.registry import built_in_backends
    from clover_lab.core.diagnostics import build_diagnostic_report
    report = build_diagnostic_report(built_in_backends())
    print("Doctor completed for Clover", report["clover_version"])
    print("[3/3] Opening scripted practice. Choose Correction test, then Run 3 checks.", flush=True)
    return 0


def main(mode: str) -> int:
    use_local_source()
    if mode == "_checks":
        return checks()
    if mode == "verify":
        code = check_and_report()
        if code:
            return code
        mode = "practice"
    if mode == "doctor":
        from clover_lab.doctor import main as doctor
        return doctor()
    from clover_lab.ui.main_window import run_app
    if mode == "practice":
        from clover_lab.practice import rehearsal
        with rehearsal() as session:
            return run_app(practice=session)
    if mode == "normal":
        return run_app()
    raise ValueError("Unknown Clover launch mode")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "verify"))
