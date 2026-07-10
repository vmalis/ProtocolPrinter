"""Metadata extraction tests."""

from __future__ import annotations

from pathlib import Path

from dicomprotoprint.dicom_scan import group_series, scan_dicom_folder
from dicomprotoprint.metadata import PHI_HIDDEN, calculate_fov, extract_series_info, extract_study_info
from dicomprotoprint.sample_data import generate_synthetic_dataset


def test_synthetic_dataset_and_scan(tmp_path: Path) -> None:
    output = tmp_path / "generated"
    paths = generate_synthetic_dataset(output)
    scan = scan_dicom_folder(output)
    assert len(paths) == 34
    assert len(scan.headers) == 34
    assert len(group_series(scan.headers)) == 3


def test_fov_calculation() -> None:
    assert calculate_fov(128, 64, [0.5, 1.25]) == "64 x 80 mm"


def test_metadata_fields_and_privacy(synthetic_data: Path) -> None:
    scan = scan_dicom_folder(synthetic_data)
    grouped = group_series(scan.headers)
    infos = [extract_series_info(headers) for headers in grouped.values()]
    study = extract_study_info(scan.headers, include_phi=False, input_folder=synthetic_data)
    assert study.fields["Patient Name"] == PHI_HIDDEN
    assert study.fields["Study UID (0020,000D)"].startswith("1.")
    assert "Input Folder" not in study.fields
    assert {info.description for info in infos} == {
        "Synthetic T1 MPRAGE",
        "Synthetic T2 TSE Axial",
        "Synthetic DWI Axial",
    }
    diffusion = next(info for info in infos if info.protocol == "DWI_AX")
    assert diffusion.fields["Advanced / Specialized MRI"]["Diffusion b-values Summary"] == "0-1000 s/mm2"
    assert diffusion.fields["Geometry"]["Field of View"] == "64 x 64 mm"
    assert diffusion.fields["Geometry"]["Acquisition Matrix"] == "64 x 64"
