#!/usr/bin/env python3
"""Generate the repository's compact synthetic MR study."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dicomprotoprint.sample_data import generate_synthetic_dataset


if __name__ == "__main__":
    output_dir = ROOT / "test_data" / "synthetic_mri"
    paths = generate_synthetic_dataset(output_dir)
    print(f"Generated {len(paths)} synthetic MR DICOM files in {output_dir}")
