"""Filesystem scanning and safe DICOM header collection."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import pydicom
from pydicom.dataset import Dataset
from pydicom.errors import InvalidDicomError


@dataclass(slots=True)
class DicomFileInfo:
    """A DICOM path and its pixel-free header."""

    path: Path
    dataset: Dataset
    study_uid: str
    series_uid: str
    sop_uid: str
    modality: str


@dataclass(slots=True)
class ScanResult:
    """Collected MR headers and human-readable scan warnings."""

    headers: list[DicomFileInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    files_seen: int = 0


def find_dicom_files(input_folder: Path) -> list[Path]:
    """Return every regular file below *input_folder* for DICOM probing."""

    return sorted(path for path in input_folder.rglob("*") if path.is_file())


def _text(dataset: Dataset, keyword: str) -> str:
    value = getattr(dataset, keyword, "")
    return str(value).strip() if value is not None else ""


def read_dicom_metadata(path: Path) -> DicomFileInfo | None:
    """Read one DICOM header without loading pixel data."""

    try:
        dataset = pydicom.dcmread(path, stop_before_pixels=True, force=False)
    except (InvalidDicomError, OSError, ValueError):
        return None
    return DicomFileInfo(
        path=path,
        dataset=dataset,
        study_uid=_text(dataset, "StudyInstanceUID"),
        series_uid=_text(dataset, "SeriesInstanceUID"),
        sop_uid=_text(dataset, "SOPInstanceUID"),
        modality=_text(dataset, "Modality"),
    )


def _unique_values(headers: Iterable[DicomFileInfo], keyword: str) -> set[str]:
    values: set[str] = set()
    for header in headers:
        value = getattr(header.dataset, keyword, None)
        if value not in (None, ""):
            values.add(str(value))
    return values


def _validate_series(headers: list[DicomFileInfo], warnings: list[str]) -> None:
    label = headers[0].series_uid
    checks = (
        ("Modality", "inconsistent modality"),
        ("PixelSpacing", "inconsistent pixel spacing"),
        ("SliceThickness", "inconsistent slice thickness"),
        ("Rows", "inconsistent rows"),
        ("Columns", "inconsistent columns"),
    )
    for keyword, message in checks:
        values = _unique_values(headers, keyword)
        if len(values) > 1:
            warnings.append(f"Series {label}: {message} ({', '.join(sorted(values))}).")


def scan_dicom_folder(input_folder: Path) -> ScanResult:
    """Recursively collect MR DICOM headers and warn about skipped files."""

    result = ScanResult()
    seen_sop_uids: set[str] = set()
    by_series: dict[tuple[str, str], list[DicomFileInfo]] = defaultdict(list)
    for path in find_dicom_files(input_folder):
        result.files_seen += 1
        info = read_dicom_metadata(path)
        if info is None:
            result.warnings.append(f"Skipped non-DICOM or unreadable file: {path}")
            continue
        if info.modality != "MR":
            result.warnings.append(
                f"Skipped non-MR DICOM object ({info.modality or 'unknown modality'}): {path}"
            )
            continue
        if not info.series_uid:
            result.warnings.append(f"Skipped MR DICOM without SeriesInstanceUID: {path}")
            continue
        if info.sop_uid and info.sop_uid in seen_sop_uids:
            result.warnings.append(f"Duplicate SOPInstanceUID {info.sop_uid}: {path}")
            continue
        if info.sop_uid:
            seen_sop_uids.add(info.sop_uid)
        result.headers.append(info)
        by_series[(info.study_uid, info.series_uid)].append(info)

    for headers in by_series.values():
        _validate_series(headers, result.warnings)
    return result


def group_series(
    dicom_headers: Iterable[DicomFileInfo],
) -> dict[tuple[str, str], list[DicomFileInfo]]:
    """Group headers by study and series UID."""

    grouped: dict[tuple[str, str], list[DicomFileInfo]] = defaultdict(list)
    for header in dicom_headers:
        grouped[(header.study_uid, header.series_uid)].append(header)
    return dict(grouped)
