#!/usr/bin/env python3
"""Embed the ProtocolPrinter Python package inside the macOS app bundle."""

from __future__ import annotations

import shutil
import tempfile
import zipapp
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "dicomprotoprint"
RESOURCES = ROOT / "ProtocolPrinter.app" / "Contents" / "Resources"
ARCHIVE = RESOURCES / "protocolprinter.pyz"


def main() -> None:
    """Build the self-contained application code archive."""

    RESOURCES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="protocolprinter-app-") as temp_name:
        source = Path(temp_name)
        shutil.copytree(
            PACKAGE,
            source / "dicomprotoprint",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        (source / "__main__.py").write_text(
            "from dicomprotoprint.launcher import main\n"
            "raise SystemExit(main())\n",
            encoding="utf-8",
        )
        zipapp.create_archive(source, target=ARCHIVE, compressed=True)
    print(f"Built {ARCHIVE}")


if __name__ == "__main__":
    main()
