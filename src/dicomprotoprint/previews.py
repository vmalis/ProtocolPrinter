"""Selective DICOM pixel loading and compact preview generation."""

from __future__ import annotations

from math import ceil, sqrt
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pydicom
from PIL import Image, ImageOps
from pydicom.dataset import Dataset

try:
    from pydicom.pixels import apply_voi_lut
except ImportError:  # pragma: no cover - compatibility with older pydicom
    from pydicom.pixel_data_handlers.util import apply_voi_lut

from .dicom_scan import DicomFileInfo


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _sort_value(header: DicomFileInfo) -> tuple[int, float, str]:
    dataset = header.dataset
    position = getattr(dataset, "ImagePositionPatient", None)
    orientation = getattr(dataset, "ImageOrientationPatient", None)
    try:
        row = np.asarray([float(value) for value in orientation[:3]])
        col = np.asarray([float(value) for value in orientation[3:6]])
        normal = np.cross(row, col)
        return 0, float(np.dot(normal, np.asarray(position, dtype=float))), str(header.path)
    except (TypeError, ValueError, IndexError):
        pass
    for priority, keyword in ((1, "SliceLocation"), (2, "InstanceNumber")):
        value = getattr(dataset, keyword, None)
        try:
            return priority, float(value), str(header.path)
        except (TypeError, ValueError):
            continue
    return 3, 0.0, str(header.path)


def sort_series_instances(headers: Sequence[DicomFileInfo]) -> list[DicomFileInfo]:
    """Sort a stack spatially when possible with stable metadata fallbacks."""

    return sorted(headers, key=_sort_value)


def _evenly_spaced(items: Sequence[DicomFileInfo], count: int) -> list[DicomFileInfo]:
    if not items or count <= 0:
        return []
    if len(items) <= count:
        return list(items)
    indices = np.linspace(0, len(items) - 1, count, dtype=int)
    return [items[index] for index in indices]


def select_representative_instances(
    series_headers: Sequence[DicomFileInfo], max_images: int
) -> list[DicomFileInfo]:
    """Choose an even montage sample without reading pixel arrays."""

    return _evenly_spaced(sort_series_instances(series_headers), max_images)


def _representative_header(series_headers: Sequence[DicomFileInfo]) -> DicomFileInfo:
    ordered = sort_series_instances(series_headers)
    b_zero = [
        header
        for header in ordered
        if _float(getattr(header.dataset, "DiffusionBValue", None), default=-1.0) == 0.0
    ]
    choices = b_zero or ordered
    return choices[len(choices) // 2]


def load_dicom_pixel_array(path: Path) -> tuple[np.ndarray, Dataset]:
    """Load pixels for a selected preview file only."""

    dataset = pydicom.dcmread(path, force=False)
    if "PixelData" not in dataset:
        raise ValueError("missing PixelData")
    return np.asarray(dataset.pixel_array), dataset


def _select_frame(array: np.ndarray, index: int | None = None) -> np.ndarray:
    if array.ndim <= 2:
        return array
    if array.ndim == 3 and array.shape[-1] in (3, 4):
        return array
    frame_index = array.shape[0] // 2 if index is None else min(index, array.shape[0] - 1)
    return array[frame_index]


def normalize_image_for_display(pixel_array: np.ndarray, dataset: Dataset) -> Image.Image:
    """Convert a DICOM pixel array into a display-ready 8-bit PIL image."""

    array = _select_frame(np.asarray(pixel_array))
    if array.ndim == 3 and array.shape[-1] in (3, 4):
        rgb = np.asarray(array[..., :3], dtype=np.float64)
        finite = np.isfinite(rgb)
        if not finite.any():
            raise ValueError("image has no finite pixels")
        low, high = np.percentile(rgb[finite], [1, 99])
        if high <= low:
            high = low + 1.0
        return Image.fromarray(np.uint8(np.clip((rgb - low) / (high - low), 0, 1) * 255), "RGB")

    array = np.asarray(array, dtype=np.float64)
    array = array * _float(getattr(dataset, "RescaleSlope", 1), 1) + _float(
        getattr(dataset, "RescaleIntercept", 0), 0
    )
    try:
        array = np.asarray(apply_voi_lut(array, dataset), dtype=np.float64)
    except Exception:
        pass
    finite = np.isfinite(array)
    if not finite.any():
        raise ValueError("image has no finite pixels")
    low, high = np.percentile(array[finite], [1, 99])
    if high <= low:
        high = low + 1.0
    scaled = np.zeros_like(array, dtype=np.float64)
    scaled[finite] = np.clip((array[finite] - low) / (high - low), 0, 1)
    image = Image.fromarray(np.uint8(scaled * 255), "L")
    if str(getattr(dataset, "PhotometricInterpretation", "")).upper() == "MONOCHROME1":
        image = ImageOps.invert(image)
    return image


def _preview_for_header(header: DicomFileInfo, frame_index: int | None = None) -> Image.Image:
    pixels, dataset = load_dicom_pixel_array(header.path)
    return normalize_image_for_display(_select_frame(pixels, frame_index), dataset)


def create_representative_preview(
    series_headers: Sequence[DicomFileInfo], output_dir: Path
) -> Path:
    """Create the representative PNG for a series."""

    output_dir.mkdir(parents=True, exist_ok=True)
    header = _representative_header(series_headers)
    output_path = output_dir / f"{header.series_uid}.representative.png"
    _preview_for_header(header).save(output_path)
    return output_path


def create_montage_preview(
    series_headers: Sequence[DicomFileInfo], output_dir: Path, max_images: int
) -> Path:
    """Create a near-square montage while loading only selected instances."""

    headers = select_representative_instances(series_headers, max_images)
    if not headers:
        raise ValueError("series has no instances")
    images: list[Image.Image] = []
    if len(headers) == 1:
        try:
            pixels, dataset = load_dicom_pixel_array(headers[0].path)
            is_rgb = pixels.ndim == 3 and pixels.shape[-1] in (3, 4)
            if pixels.ndim >= 3 and not is_rgb:
                indices = np.linspace(0, pixels.shape[0] - 1, min(max_images, pixels.shape[0]), dtype=int)
                images = [
                    normalize_image_for_display(_select_frame(pixels, int(index)), dataset)
                    for index in indices
                ]
        except Exception:
            images = []
    if not images:
        for header in headers:
            try:
                images.append(_preview_for_header(header))
            except Exception:
                continue
    if not images:
        raise ValueError("no selected image could be decoded")
    size = 144
    tiles = [ImageOps.contain(image.convert("L"), (size, size)) for image in images]
    cols = ceil(sqrt(len(tiles)))
    rows = ceil(len(tiles) / cols)
    montage = Image.new("L", (cols * size, rows * size), color=0)
    for index, tile in enumerate(tiles):
        x = (index % cols) * size + (size - tile.width) // 2
        y = (index // cols) * size + (size - tile.height) // 2
        montage.paste(tile, (x, y))
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{headers[0].series_uid}.montage.png"
    montage.save(output_path)
    return output_path
