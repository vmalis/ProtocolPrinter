# DICOMprotoPrint

`DICOMprotoPrint` is a production-oriented command-line tool for MRI DICOM
folders. It scans DICOM headers recursively, groups MR images into series,
summarizes protocol metadata, selects a small number of images for visual
previews, and writes a polished PDF report. An optional JSON export exposes the
same structured metadata for downstream processing.

Metadata scanning uses `pydicom.dcmread(..., stop_before_pixels=True)`. Pixel
data is loaded only for selected representative images and montage tiles.
Unreadable files, non-DICOM files, non-MR DICOM objects, missing optional tags,
and preview failures are reported as warnings rather than fatal errors.

## Installation

Python 3.10 or newer is required.

Recommended macOS setup:

```bash
chmod +x scripts/install_protocolprinter.sh
./scripts/install_protocolprinter.sh
```

The installer creates a local `.venv`, installs dependencies, refreshes
`ProtocolPrinter.app`, and links `protocolprinter` and `DICOMprotoPrint` into
`~/.local/bin`.

If Terminal cannot find `protocolprinter` after installation, add this to your
shell profile and open a new Terminal window:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Manual editable install:

```bash
pip install -e .
```

To install dependencies directly:

```bash
pip install -r requirements.txt
```

## Synthetic Test Data

The repository includes a generator for a compact, distributable synthetic
brain MRI study. It creates T1-weighted 3D, T2-weighted 2D, and diffusion-like
series with simple generated grayscale pixel arrays:

```bash
python scripts/generate_test_data.py
```

The generated files are written to `test_data/synthetic_mri/`. They contain no
real patient data.

## Usage

```bash
DICOMprotoPrint test_data/synthetic_mri --output MRI_protocol_summary.pdf
DICOMprotoPrint test_data/synthetic_mri --output MRI_protocol_summary.pdf --montage-slices 16
DICOMprotoPrint test_data/synthetic_mri --no-images
DICOMprotoPrint test_data/synthetic_mri --json metadata.json
```

The shorter `protocolprinter` executable supports both terminal and GUI use:

```bash
# Open the desktop GUI
protocolprinter

# Run directly in the terminal
protocolprinter --input /path/to/dicom_folder --output report.pdf

# The requested single-dash spelling is also accepted
protocolprinter -input /path/to/dicom_folder -output report.pdf
```

On macOS, double-click `ProtocolPrinter.app` in the repository folder to open
the same GUI. It has input and output path fields, a progress bar, a scrolling
log, and a completion indicator. After a report finishes, the controls are
re-enabled so another dataset can be processed.

When an input folder is selected in the GUI, the output PDF defaults to the
same name as the input folder, for example `Brain MRI` -> `Brain MRI.pdf`. If
you manually choose a custom output path, the GUI keeps that custom path.

Enable `Process each child folder inside selected input folder` to batch a
parent folder containing multiple study folders. Each immediate child folder is
processed as its own study, and PDFs are saved in the selected output folder
using each child folder name.

The GUI also has optional archive checkboxes:

- `Zip input folder after successful PDF` creates a sibling archive named
  after the processed input folder, for example `study_folder.zip`.
- `Remove original folder after zip succeeds` deletes the original input folder
  only after the report and ZIP archive both complete successfully. In batch
  mode, these archive options apply to each processed child folder.

The optional spreadsheet field can create or append an `.xlsx` workbook after
each successful report. It preserves existing columns, fills values from the
first readable DICOM header in each study folder, and skips duplicate studies
when a matching StudyInstanceUID is already present. When `Pig Study` is
enabled, it parses and normalizes `PIG ID`, `PIG TP`, and `Time Point` values:
for example `YP9TP5` becomes `YP09`, `TP05`, and `90 days`. Baseline is
`TP01`, 72hr is `TP02`, 30 days is `TP03`, 60 days is `TP04`, and 90 days is
`TP05`. Generated PDFs are added as openable workbook links in PDF/report
columns.

After changing the Python source, refresh the code embedded in the app bundle:

```bash
python scripts/build_macos_app.py
```

Useful options:

```text
--include-phi          Include Patient Name and Referring Physician Name
--include-private      Enable optional private metadata extraction
--no-private           Explicitly disable private metadata extraction
--montage-slices N     Maximum montage images per series (default: 16)
--no-images            Skip previews entirely
--verbose, -v          Print progress
--version              Print package version
```

The default output path is `MRI_protocol_summary.pdf` in the current working
directory.

## Privacy

Reports show Patient ID by default, but hide Patient Name and Referring
Physician Name. Use `--include-phi` only when the report will be handled
appropriately. Private vendor tags are disabled unless `--include-private` is
passed.

## Report Contents

The PDF includes:

- Study and dataset information
- A compact all-series summary table
- Representative images and selected-slice montages
- Per-series identification, geometry, timing, acquisition, coil, and advanced
  MRI metadata tables
- Page numbers and generation timestamp footer

## Limitations

- The tool is intended only for MR DICOM objects.
- Vendor-specific private tags vary substantially; standard MRI fields are the
  portable baseline.
- Compressed transfer syntaxes may require optional pydicom pixel-decoding
  dependencies for previews. Metadata reporting still works if decoding fails.
- Enhanced MR functional-group metadata is included when safely accessible,
  but highly vendor-specific enhanced objects may require additional mappings.

## Development

```bash
python scripts/generate_test_data.py
pytest
```
