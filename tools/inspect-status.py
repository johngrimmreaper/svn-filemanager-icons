#!/usr/bin/env python3
"""Print emblem decisions for a directory using the pure-Python core."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from svn_filemanager_icons_core import directory_status  # noqa: E402


def main() -> int:
    directory = sys.argv[1] if len(sys.argv) > 1 else "."
    for path, emblem in sorted(directory_status(directory).items()):
        print(f"{emblem:18} {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
