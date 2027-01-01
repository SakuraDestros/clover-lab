from __future__ import annotations

import json

from clover_lab.backends.registry import built_in_backends
from clover_lab.core.diagnostics import build_diagnostic_report


def main() -> int:
    report = build_diagnostic_report(built_in_backends())
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
