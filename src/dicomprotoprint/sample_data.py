"""Generate a small synthetic MR study for demos and tests."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, MRImageStorage, generate_uid


@dataclass(frozen=True, slots=True)
class SyntheticSeries:
    """Configuration for one generated MRI series."""

    number: int
    description: str
    protocol: str
    sequence: str
    scanning_sequence: str
    variant: str
    acquisition_type: str
    count: int
    thickness: float
    spacing: float
    tr: float
    te: float
    flip_angle: float
    inversion_time: float | None = None
    diffusion: bool = False


SERIES = (
    SyntheticSeries(1, "Synthetic T1 MPRAGE", "T1_MPRAGE", "*tfl3d1", "GR", "SK", "3D", 12, 1.0, 1.0, 2300, 2.9, 9, 900),
    SyntheticSeries(2, "Synthetic T2 TSE Axial", "T2_TSE_AX", "*tse2d1", "SE", "SK", "2D", 10, 4.0, 4.5, 5000, 95, 120),
    SyntheticSeries(3, "Synthetic DWI Axial", "DWI_AX", "*ep_b0_1000", "EP", "SK", "2D", 12, 4.0, 4.5, 4200, 82, 90, diffusion=True),
)


def _pixel_array(series: SyntheticSeries, index: int, rows: int = 64, cols: int = 64) -> np.ndarray:
    y, x = np.mgrid[:rows, :cols]
    cx = cols / 2 + np.sin(index / 2) * 2
    cy = rows / 2 + np.cos(index / 3) * 2
    radius = 18 - abs(index - series.count / 2) * 0.55
    anatomy = np.exp(-(((x - cx) ** 2 + (y - cy) ** 2) / max(radius**2, 1))) * 2500
    ring = (((x - cx) ** 2 + (y - cy) ** 2) < max(radius - 5, 2) ** 2) * 800
    texture = (np.sin(x / 4) + np.cos(y / 5)) * 90
    return np.clip(anatomy + ring + texture + 100, 0, 4095).astype(np.uint16)


def _dataset(
    output_path: Path,
    study_uid: str,
    series_uid: str,
    series: SyntheticSeries,
    index: int,
) -> FileDataset:
    sop_uid = generate_uid()
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = MRImageStorage
    file_meta.MediaStorageSOPInstanceUID = sop_uid
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    file_meta.ImplementationClassUID = generate_uid()
    dataset = FileDataset(str(output_path), {}, file_meta=file_meta, preamble=b"\0" * 128)
    dataset.SOPClassUID = MRImageStorage
    dataset.SOPInstanceUID = sop_uid
    dataset.StudyInstanceUID = study_uid
    dataset.SeriesInstanceUID = series_uid
    dataset.Modality = "MR"
    dataset.PatientID = "SYNTHETIC-001"
    dataset.PatientName = "Synthetic^Patient"
    dataset.ReferringPhysicianName = "Synthetic^Physician"
    dataset.StudyDate = "20260115"
    dataset.StudyTime = "101530"
    dataset.AccessionNumber = "SYNTHETIC"
    dataset.StudyDescription = "Synthetic Brain MRI Protocol"
    dataset.InstitutionName = "Synthetic Imaging Center"
    dataset.Manufacturer = "DICOMprotoPrint"
    dataset.ManufacturerModelName = "Synthetic MR 3T"
    dataset.MagneticFieldStrength = "3"
    dataset.DeviceSerialNumber = "SYNTH-MR-001"
    dataset.SoftwareVersions = "0.1"
    dataset.StationName = "SYNTH-STATION"
    dataset.SeriesNumber = series.number
    dataset.SeriesDescription = series.description
    dataset.ProtocolName = series.protocol
    dataset.SequenceName = series.sequence
    dataset.ScanningSequence = series.scanning_sequence
    dataset.SequenceVariant = series.variant
    dataset.ScanOptions = "FS" if series.diffusion else ""
    dataset.MRAcquisitionType = series.acquisition_type
    dataset.AcquisitionContrast = "DIFFUSION" if series.diffusion else "T1" if series.number == 1 else "T2"
    dataset.ImageType = ["ORIGINAL", "PRIMARY", "M", "ND"]
    dataset.BodyPartExamined = "BRAIN"
    dataset.PatientPosition = "HFS"
    dataset.Rows = 64
    dataset.Columns = 64
    dataset.PixelSpacing = [1.0, 1.0]
    dataset.SliceThickness = series.thickness
    dataset.SpacingBetweenSlices = series.spacing
    dataset.ImagePositionPatient = [0.0, 0.0, float(index) * series.spacing]
    dataset.ImageOrientationPatient = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
    dataset.SliceLocation = float(index) * series.spacing
    dataset.InstanceNumber = index + 1
    dataset.RepetitionTime = series.tr
    dataset.EchoTime = series.te
    dataset.FlipAngle = series.flip_angle
    if series.inversion_time is not None:
        dataset.InversionTime = series.inversion_time
    dataset.EchoTrainLength = 1 if series.number == 1 else 16
    dataset.NumberOfAverages = 1
    dataset.PercentPhaseFieldOfView = 100
    dataset.PercentSampling = 100
    dataset.AcquisitionMatrix = [0, 64, 64, 0]
    dataset.ReconstructionDiameter = 64
    dataset.ReceiveCoilName = "SYNTH_HEAD_32"
    dataset.TransmitCoilName = "BODY"
    dataset.SAR = 0.8
    if series.diffusion:
        dataset.DiffusionBValue = 0 if index < series.count // 2 else 1000
        dataset.DiffusionGradientOrientation = [0.0, 0.0, 0.0] if index < series.count // 2 else [1.0, 0.0, 0.0]
    dataset.SamplesPerPixel = 1
    dataset.PhotometricInterpretation = "MONOCHROME2"
    dataset.BitsAllocated = 16
    dataset.BitsStored = 12
    dataset.HighBit = 11
    dataset.PixelRepresentation = 0
    dataset.RescaleSlope = 1
    dataset.RescaleIntercept = 0
    dataset.WindowCenter = 1400
    dataset.WindowWidth = 2600
    dataset.PixelData = _pixel_array(series, index).tobytes()
    return dataset


def generate_synthetic_dataset(output_dir: Path) -> list[Path]:
    """Generate three compact synthetic MR series containing no real PHI."""

    output_dir.mkdir(parents=True, exist_ok=True)
    study_uid = generate_uid()
    written: list[Path] = []
    for series in SERIES:
        series_dir = output_dir / f"{series.number:02d}_{series.protocol}"
        series_dir.mkdir(parents=True, exist_ok=True)
        series_uid = generate_uid()
        for index in range(series.count):
            output_path = series_dir / f"IM-{index + 1:04d}.dcm"
            _dataset(output_path, study_uid, series_uid, series, index).save_as(
                output_path, enforce_file_format=True
            )
            written.append(output_path)
    return written
