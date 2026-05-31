"""Preview image tests."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from dicomprotoprint.dicom_scan import group_series, scan_dicom_folder
from dicomprotoprint.previews import create_montage_preview, create_representative_preview


def test_representative_image_and_montage(synthetic_data: Path, tmp_path: Path) -> None:
    scan = scan_dicom_folder(synthetic_data)
    headers = next(iter(group_series(scan.headers).values()))
    representative = create_representative_preview(headers, tmp_path / "previews")
    montage = create_montage_preview(headers, tmp_path / "previews", max_images=9)
    assert representative.exists()
    assert montage.exists()
    assert Image.open(representative).mode == "L"
    assert Image.open(montage).width > Image.open(representative).width
