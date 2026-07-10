"""Command-line interface for DICOMprotoPrint."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Sequence

from . import __version__
from .dicom_scan import group_series, scan_dicom_folder
from .metadata import extract_series_info, extract_study_info, series_sort_key
from .pdf_report import build_pdf_report
from .previews import create_montage_preview, create_representative_preview


def build_parser(prog: str = "DICOMprotoPrint") -> argparse.ArgumentParser:
    """Create the CLI parser."""

    parser = argparse.ArgumentParser(
        prog=prog,
        description="Generate an MRI DICOM protocol summary PDF.",
    )
    parser.add_argument(
        "input_folder",
        nargs="?",
        type=Path,
        help="Folder recursively scanned for MR DICOM files",
    )
    parser.add_argument(
        "-i",
        "--input",
        "-input",
        dest="input_option",
        type=Path,
        help="Folder recursively scanned for MR DICOM files",
    )
    parser.add_argument(
        "-o",
        "--output",
        "-output",
        type=Path,
        default=Path("MRI_protocol_summary.pdf"),
    )
    parser.add_argument("--include-phi", action="store_true", help="Include patient and referrer names")
    parser.add_argument("--json", dest="json_path", type=Path, help="Optional structured metadata JSON output")
    parser.add_argument("--montage-slices", type=int, default=16, metavar="N")
    parser.add_argument("--no-images", action="store_true", help="Skip representative images and montages")
    private = parser.add_mutually_exclusive_group()
    private.add_argument("--include-private", action="store_true", help="Enable optional private metadata extraction")
    private.add_argument("--no-private", action="store_true", help="Disable private metadata extraction")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _say(enabled: bool, message: str) -> None:
    if enabled:
        print(message, file=sys.stderr)


def _write_json(path: Path, study, series_infos, warnings: list[str]) -> None:
    payload = {
        "study": study.to_dict(),
        "series": [info.to_dict() for info in series_infos],
        "warnings": warnings,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def run(arguments: argparse.Namespace) -> int:
    """Execute one report generation request and return an exit status."""

    input_folder = arguments.input_option or arguments.input_folder
    if arguments.input_option and arguments.input_folder:
        print("error: provide the input folder either positionally or with --input, not both", file=sys.stderr)
        return 2
    if input_folder is None:
        print("error: an input folder is required", file=sys.stderr)
        return 2
    if not input_folder.is_dir():
        print(f"error: input folder does not exist or is not a directory: {input_folder}", file=sys.stderr)
        return 2
    if arguments.montage_slices < 1:
        print("error: --montage-slices must be at least 1", file=sys.stderr)
        return 2
    _say(arguments.verbose, f"Scanning {input_folder} ...")
    scan = scan_dicom_folder(input_folder)
    if not scan.headers:
        print("error: no MR DICOM files found", file=sys.stderr)
        return 3
    grouped = group_series(scan.headers)
    series_infos = [
        extract_series_info(headers, include_private=arguments.include_private)
        for headers in grouped.values()
    ]
    series_infos.sort(key=series_sort_key)
    study = extract_study_info(scan.headers, arguments.include_phi, input_folder)
    _say(arguments.verbose, f"Found {len(scan.headers)} MR objects in {len(series_infos)} series.")
    with tempfile.TemporaryDirectory(prefix="dicomprotoprint-") as temp_name:
        preview_dir = Path(temp_name)
        if not arguments.no_images:
            for info in series_infos:
                _say(arguments.verbose, f"Generating previews for series {info.number}: {info.description}")
                try:
                    info.representative_image = create_representative_preview(info.instances, preview_dir)
                except Exception as exc:
                    scan.warnings.append(
                        f"Series {info.number}: failed representative preview generation ({exc})."
                    )
                try:
                    info.montage_image = create_montage_preview(
                        info.instances, preview_dir, arguments.montage_slices
                    )
                except Exception as exc:
                    scan.warnings.append(f"Series {info.number}: failed montage generation ({exc}).")
        _say(arguments.verbose, f"Writing PDF report to {arguments.output} ...")
        try:
            build_pdf_report(study, series_infos, scan.warnings, arguments.output, not arguments.no_images)
        except Exception as exc:
            print(f"error: could not write PDF report: {exc}", file=sys.stderr)
            return 4
        if arguments.json_path:
            _say(arguments.verbose, f"Writing JSON metadata to {arguments.json_path} ...")
            try:
                _write_json(arguments.json_path, study, series_infos, scan.warnings)
            except OSError as exc:
                print(f"error: could not write JSON metadata: {exc}", file=sys.stderr)
                return 4
    _say(arguments.verbose, "Done.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""

    return run(build_parser().parse_args(argv))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
