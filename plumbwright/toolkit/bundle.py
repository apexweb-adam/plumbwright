"""Packs the toolkit into one runnable file, so it can be copied into a task container."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

MODULES = ("units", "docs", "register", "gate", "cli")


def build() -> bytes:
    """A reproducible zipapp: the same sources always give the same bytes."""
    here = Path(__file__).parent
    parts = {"pw/__init__.py": "", "__main__.py": "import sys\nfrom pw.cli import main\nsys.exit(main())\n"}
    parts |= {f"pw/{name}.py": (here / f"{name}.py").read_text(encoding="utf-8") for name in MODULES}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in sorted(parts.items()):
            archive.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), text.encode(), zipfile.ZIP_DEFLATED)
    return b"#!/usr/bin/env python3\n" + buffer.getvalue()
