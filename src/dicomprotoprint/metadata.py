"""MRI metadata extraction, aggregation, and JSON serialization."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
from pydicom.dataset import Dataset
from pydicom.multival import MultiValue

from .dicom_scan import DicomFileInfo

NA = "N/A"
PHI_HIDDEN = "Hidden; use --include-phi to include"


def _clean_scalar(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, (MultiValue, list, tuple)):
        return [_clean_scalar(item) for item in value]
    return value


def _display(value: Any) -> str:
    value = _clean_scalar(value)
    if value is None:
        return NA
    if isinstance(value, list):
        return " x ".join(_display(item) for item in value)
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _numeric(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def summarize_values(values: Iterable[Any], suffix: str = "", limit: int = 120) -> str:
    """Summarize common or varying values while handling DICOM multi-values."""

    cleaned = [_clean_scalar(value) for value in values]
    cleaned = [value for value in cleaned if value is not None]
    if not cleaned:
        return NA
    rendered = [_display(value) for value in cleaned]
    unique = list(dict.fromkeys(rendered))
    if len(unique) == 1:
        return f"{unique[0]}{suffix}"
    numeric = [_numeric(value) for value in cleaned]
    if all(value is not None for value in numeric):
        low, high = min(numeric), max(numeric)
        text = _display(low) if low == high else f"{_display(low)}-{_display(high)}"
        return f"{text}{suffix}"
    text = "; ".join(unique)
    if len(text) > limit:
        text = f"{text[: limit - 3]}..."
    return f"{text}{suffix}"


def _values(headers: Iterable[DicomFileInfo], keyword: str) -> list[Any]:
    return [getattr(header.dataset, keyword, None) for header in headers]


def _first(headers: Sequence[DicomFileInfo], keyword: str) -> Any:
    for header in headers:
        value = getattr(header.dataset, keyword, None)
        if value not in (None, ""):
            return value
    return None


def _format_date(value: Any) -> str:
    text = str(value or "")
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text or NA


def _format_time(value: Any) -> str:
    text = str(value or "")
    if len(text) >= 6:
        return f"{text[:2]}:{text[2:4]}:{text[4:]}"
    return text or NA


def calculate_fov(rows: Any, cols: Any, pixel_spacing: Any) -> str:
    """Calculate field of view as row-by-column extent in millimeters."""

    try:
        spacing = list(pixel_spacing)
        row_fov = float(rows) * float(spacing[0])
        col_fov = float(cols) * float(spacing[1])
    except (TypeError, ValueError, IndexError):
        return NA
    return f"{row_fov:.4g} x {col_fov:.4g} mm"


def infer_orientation(headers: Sequence[DicomFileInfo]) -> str:
    """Infer the closest anatomical acquisition plane from direction cosines."""

    orientation = _first(headers, "ImageOrientationPatient")
    try:
        vector = np.asarray([float(value) for value in orientation], dtype=float)
        normal = np.abs(np.cross(vector[:3], vector[3:6]))
        axis = int(np.argmax(normal))
        if normal[axis] < 0.8:
            return "Oblique"
        return ("Sagittal", "Coronal", "Axial")[axis]
    except (TypeError, ValueError, IndexError):
        return NA


def _slice_gap(headers: Sequence[DicomFileInfo]) -> str:
    spacing = [_numeric(value) for value in _values(headers, "SpacingBetweenSlices")]
    thickness = [_numeric(value) for value in _values(headers, "SliceThickness")]
    gaps = [
        space - thick
        for space, thick in zip(spacing, thickness)
        if space is not None and thick is not None
    ]
    return summarize_values(gaps, " mm")


def _enhanced_values(headers: Sequence[DicomFileInfo]) -> dict[str, str]:
    keys = (
        "InStackPositionNumber",
        "DimensionIndexValues",
        "FrameAcquisitionNumber",
        "FrameComments",
    )
    collected: dict[str, list[Any]] = {key: [] for key in keys}
    for header in headers:
        dataset = header.dataset
        for key in keys:
            collected[key].append(getattr(dataset, key, None))
        for group in getattr(dataset, "PerFrameFunctionalGroupsSequence", []):
            for key in keys:
                collected[key].append(getattr(group, key, None))
    return {key: summarize_values(values) for key, values in collected.items()}


@dataclass(slots=True)
class StudyInfo:
    """Study-level report metadata."""

    fields: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SeriesInfo:
    """Aggregated series metadata and generated preview paths."""

    study_uid: str
    series_uid: str
    number: str
    description: str
    protocol: str
    plane: str
    image_count: int
    fields: dict[str, dict[str, str]]
    instances: list[DicomFileInfo] = field(repr=False)
    representative_image: Path | None = None
    montage_image: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "study_uid": self.study_uid,
            "series_uid": self.series_uid,
            "number": self.number,
            "description": self.description,
            "protocol": self.protocol,
            "plane": self.plane,
            "image_count": self.image_count,
            "fields": self.fields,
            "representative_preview_available": self.representative_image is not None,
            "montage_preview_available": self.montage_image is not None,
        }


def extract_study_info(
    headers: Sequence[DicomFileInfo], include_phi: bool, input_folder: Path
) -> StudyInfo:
    """Extract a representative study header with privacy defaults."""

    fields = {
        "Patient ID": _display(_first(headers, "PatientID")),
        "Study UID (0020,000D)": _display(_first(headers, "StudyInstanceUID")),
        "Patient Name": _display(_first(headers, "PatientName")) if include_phi else PHI_HIDDEN,
        "Study Date": _format_date(_first(headers, "StudyDate")),
        "Study Time": _format_time(_first(headers, "StudyTime")),
        "Accession Number": _display(_first(headers, "AccessionNumber")),
        "Study Description": _display(_first(headers, "StudyDescription")),
        "Institution Name": _display(_first(headers, "InstitutionName")),
        "Station Name": _display(_first(headers, "StationName")),
        "Manufacturer": _display(_first(headers, "Manufacturer")),
        "Manufacturer Model Name": _display(_first(headers, "ManufacturerModelName")),
        "Magnetic Field Strength": summarize_values(_values(headers, "MagneticFieldStrength"), " T"),
        "Device Serial Number": _display(_first(headers, "DeviceSerialNumber")),
        "Software Versions": summarize_values(_values(headers, "SoftwareVersions")),
        "Referring Physician Name": (
            _display(_first(headers, "ReferringPhysicianName")) if include_phi else PHI_HIDDEN
        ),
        "Modality": summarize_values(_values(headers, "Modality")),
        "Report Generated": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return StudyInfo(fields)


def _matrix(headers: Sequence[DicomFileInfo]) -> str:
    matrices: list[list[Any]] = []
    for value in _values(headers, "AcquisitionMatrix"):
        cleaned = _clean_scalar(value)
        if not isinstance(cleaned, list):
            continue
        dimensions = [
            item
            for item in cleaned
            if (number := _numeric(item)) is not None and number != 0
        ]
        if dimensions:
            matrices.append(dimensions)
    return summarize_values(matrices)


def _diffusion_summary(headers: Sequence[DicomFileInfo]) -> str:
    return summarize_values(_values(headers, "DiffusionBValue"), " s/mm2")


def _private_summary(headers: Sequence[DicomFileInfo]) -> str:
    values: dict[str, list[Any]] = {}
    for header in headers:
        for element in header.dataset.iterall():
            if not element.tag.is_private or isinstance(element.value, bytes):
                continue
            label = f"{element.tag} {element.name}"
            values.setdefault(label, []).append(element.value)
    if not values:
        return "No readable private metadata found"
    summaries = [
        f"{label}: {summarize_values(items, limit=48)}"
        for label, items in sorted(values.items())[:12]
    ]
    if len(values) > 12:
        summaries.append(f"... {len(values) - 12} more private tags")
    return " | ".join(summaries)


def extract_series_info(
    headers: Sequence[DicomFileInfo], include_private: bool = False
) -> SeriesInfo:
    """Aggregate MRI metadata for a single series."""

    rows = _first(headers, "Rows")
    cols = _first(headers, "Columns")
    spacing = _first(headers, "PixelSpacing")
    enhanced = _enhanced_values(headers)
    groups = {
        "Identification": {
            "Series Number": summarize_values(_values(headers, "SeriesNumber")),
            "Series Description": summarize_values(_values(headers, "SeriesDescription")),
            "Protocol Name": summarize_values(_values(headers, "ProtocolName")),
            "Sequence Name": summarize_values(_values(headers, "SequenceName")),
            "Scanning Sequence": summarize_values(_values(headers, "ScanningSequence")),
            "Sequence Variant": summarize_values(_values(headers, "SequenceVariant")),
            "Scan Options": summarize_values(_values(headers, "ScanOptions")),
            "MR Acquisition Type": summarize_values(_values(headers, "MRAcquisitionType")),
            "Acquisition Contrast": summarize_values(_values(headers, "AcquisitionContrast")),
            "Image Type": summarize_values(_values(headers, "ImageType")),
            "Body Part Examined": summarize_values(_values(headers, "BodyPartExamined")),
            "Patient Position": summarize_values(_values(headers, "PatientPosition")),
            "Laterality": summarize_values(_values(headers, "Laterality")),
            "Acquisition Plane": infer_orientation(headers),
            "Number of Images / Files": str(len(headers)),
        },
        "Geometry": {
            "Rows x Columns": f"{_display(rows)} x {_display(cols)}",
            "Pixel Spacing": summarize_values(_values(headers, "PixelSpacing"), " mm"),
            "Field of View": calculate_fov(rows, cols, spacing),
            "Slice Thickness": summarize_values(_values(headers, "SliceThickness"), " mm"),
            "Spacing Between Slices": summarize_values(
                _values(headers, "SpacingBetweenSlices"), " mm"
            ),
            "Slice Gap": _slice_gap(headers),
            "Acquisition Matrix": _matrix(headers),
            "Reconstruction Diameter": summarize_values(
                _values(headers, "ReconstructionDiameter"), " mm"
            ),
        },
        "Timing and Contrast": {
            "Repetition Time (TR)": summarize_values(_values(headers, "RepetitionTime"), " ms"),
            "Echo Time (TE)": summarize_values(_values(headers, "EchoTime"), " ms"),
            "Inversion Time (TI)": summarize_values(_values(headers, "InversionTime"), " ms"),
            "Flip Angle": summarize_values(_values(headers, "FlipAngle"), " deg"),
            "Echo Train Length / Turbo Factor": summarize_values(
                _values(headers, "EchoTrainLength")
            ),
            "Echo Number": summarize_values(_values(headers, "EchoNumbers")),
            "Number of Averages / NEX": summarize_values(_values(headers, "NumberOfAverages")),
            "Trigger Time": summarize_values(_values(headers, "TriggerTime"), " ms"),
            "Temporal Resolution": summarize_values(_values(headers, "TemporalResolution"), " ms"),
            "Number of Temporal Positions": summarize_values(
                _values(headers, "NumberOfTemporalPositions")
            ),
            "Temporal Position Identifier": summarize_values(
                _values(headers, "TemporalPositionIdentifier")
            ),
            "Cardiac Number of Images": summarize_values(_values(headers, "CardiacNumberOfImages")),
        },
        "Acquisition": {
            "Percent Phase Field of View": summarize_values(
                _values(headers, "PercentPhaseFieldOfView"), "%"
            ),
            "Percent Sampling": summarize_values(_values(headers, "PercentSampling"), "%"),
            "SAR": summarize_values(_values(headers, "SAR"), " W/kg"),
            "Contrast / Bolus Agent": summarize_values(_values(headers, "ContrastBolusAgent")),
            "Contrast / Bolus Volume": summarize_values(_values(headers, "ContrastBolusVolume"), " mL"),
            "Contrast / Bolus Route": summarize_values(_values(headers, "ContrastBolusRoute")),
        },
        "Coils and Hardware": {
            "Receive Coil Name": summarize_values(_values(headers, "ReceiveCoilName")),
            "Transmit Coil Name": summarize_values(_values(headers, "TransmitCoilName")),
        },
        "Advanced / Specialized MRI": {
            "Diffusion b-value": summarize_values(_values(headers, "DiffusionBValue"), " s/mm2"),
            "Diffusion Gradient Direction": summarize_values(
                _values(headers, "DiffusionGradientOrientation")
            ),
            "Diffusion b-values Summary": _diffusion_summary(headers),
            "In-stack Position Number": enhanced["InStackPositionNumber"],
            "Dimension Index Values": enhanced["DimensionIndexValues"],
            "Frame Acquisition Number": enhanced["FrameAcquisitionNumber"],
            "Frame Comments": enhanced["FrameComments"],
        },
    }
    if include_private:
        groups["Advanced / Specialized MRI"]["Private Metadata"] = _private_summary(headers)
    return SeriesInfo(
        study_uid=headers[0].study_uid,
        series_uid=headers[0].series_uid,
        number=summarize_values(_values(headers, "SeriesNumber")),
        description=summarize_values(_values(headers, "SeriesDescription")),
        protocol=summarize_values(_values(headers, "ProtocolName")),
        plane=infer_orientation(headers),
        image_count=len(headers),
        fields=groups,
        instances=list(headers),
    )


def series_sort_key(info: SeriesInfo) -> tuple[float, str]:
    """Sort series numerically when possible, then by description."""

    try:
        number = float(info.number)
    except ValueError:
        number = float("inf")
    return number, info.description.casefold()
