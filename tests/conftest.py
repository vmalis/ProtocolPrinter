"""Shared synthetic DICOM fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from dicomprotoprint.sample_data import generate_synthetic_dataset


@pytest.fixture()
def synthetic_data(tmp_path: Path) -> Path:
    output = tmp_path / "synthetic_mri"
    generate_synthetic_dataset(output)
    return output
