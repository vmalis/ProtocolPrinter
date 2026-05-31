"""End-to-end CLI tests."""

from __future__ import annotations

import json
from pathlib import Path

from dicomprotoprint.cli import main


def test_cli_generates_pdf_and_json(synthetic_data: Path, tmp_path: Path) -> None:
    pdf_path = tmp_path / "report.pdf"
    json_path = tmp_path / "metadata.json"
    status = main(
        [
            str(synthetic_data),
            "--output",
            str(pdf_path),
            "--json",
            str(json_path),
            "--montage-slices",
            "6",
        ]
    )
    assert status == 0
    assert pdf_path.stat().st_size > 1000
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(payload["series"]) == 3
    assert payload["study"]["fields"]["Patient Name"].startswith("Hidden")


def test_cli_no_images(synthetic_data: Path, tmp_path: Path) -> None:
    pdf_path = tmp_path / "report-no-images.pdf"
    assert main([str(synthetic_data), "-o", str(pdf_path), "--no-images"]) == 0
    assert pdf_path.stat().st_size > 1000
