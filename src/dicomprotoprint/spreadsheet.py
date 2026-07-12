"""Spreadsheet export and append support for generated protocol reports."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import pydicom
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet
from pydicom.datadict import keyword_for_tag, tag_for_keyword
from pydicom.dataset import Dataset
from pydicom.multival import MultiValue
from pydicom.tag import Tag

from .dicom_scan import find_dicom_files

DEFAULT_HEADERS = [
    "Acqusition date",
    "Acquisition time",
    "PIG ID",
    "PIG TP",
    "PIG ID",
    "SCAN ID",
    "Patient ID (MANUAL FIELD)",
    "Study UID",
    "Archive",
    "Protocol",
]

PDF_HEADERS = {
    "pdf",
    "report",
    "reportpdf",
    "pdffile",
    "protocolpdf",
    "protocol",
    "hyperlink",
    "link",
}
FOLDER_HEADERS = {"folder", "folderpath", "inputfolder", "studypath", "studyfolder"}
ZIP_HEADERS = {"zip", "zippath", "archive", "archivepath"}
PIG_ID_PATTERN = re.compile(r"YP[\w-]*?\d+", re.IGNORECASE)
PIG_TP_PATTERN = re.compile(r"TP[\w-]*?\d+", re.IGNORECASE)
BASELINE_PATTERN = re.compile(r"baseline", re.IGNORECASE)
SEVENTY_TWO_HOUR_PATTERN = re.compile(r"72\s*hrs?", re.IGNORECASE)


@dataclass(slots=True)
class SpreadsheetUpdateResult:
    """Summary of spreadsheet append behavior."""

    appended: int = 0
    skipped_existing: int = 0
    skipped_no_header: int = 0


def update_spreadsheet(
    workbook_path: Path,
    studies: Iterable[tuple[Path, Path]],
    embed_pdfs: bool = False,
    pig_study: bool = False,
) -> SpreadsheetUpdateResult:
    """Append successful study rows to an existing or new workbook."""

    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    if workbook_path.exists():
        workbook = load_workbook(workbook_path)
        sheet = workbook.active
    else:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "masterSheet"
        sheet.append(DEFAULT_HEADERS)
        for cell in sheet[1]:
            cell.font = Font(bold=True)

    headers = _headers(sheet)
    if not headers:
        sheet.append(DEFAULT_HEADERS)
        headers = _headers(sheet)
    existing_keys = _existing_keys(sheet, headers)
    result = SpreadsheetUpdateResult()
    for study_folder, pdf_path in studies:
        dataset = first_dicom_dataset(study_folder)
        if dataset is None:
            result.skipped_no_header += 1
            continue
        row_values = row_for_dataset(headers, dataset, study_folder, pdf_path, sheet, pig_study)
        key = unique_key(headers, row_values)
        if key and key in existing_keys:
            result.skipped_existing += 1
            continue
        row_index = sheet.max_row + 1
        sheet.append(row_values)
        _style_archive_cell(sheet, headers, row_index, workbook_path, study_folder)
        _style_pdf_cell(sheet, headers, row_index, workbook_path, pdf_path, embed_pdfs)
        if key:
            existing_keys.add(key)
        result.appended += 1
    sort_sheet_by_acquisition_datetime(sheet)
    _autosize_columns(sheet)
    workbook.save(workbook_path)
    return result


def first_dicom_dataset(study_folder: Path) -> Dataset | None:
    """Return the first readable DICOM header in a folder, pixel-free."""

    for path in find_dicom_files(study_folder):
        try:
            return pydicom.dcmread(path, stop_before_pixels=True, force=False)
        except Exception:
            continue
    return None


def row_for_dataset(
    headers: list[str],
    dataset: Dataset,
    study_folder: Path,
    pdf_path: Path,
    sheet: Worksheet | None = None,
    pig_study: bool = False,
) -> list[Any]:
    """Create a row matching an arbitrary master sheet header list."""

    pig_id, pig_tp = parse_pig_fields(dataset) if pig_study else ("", "")
    values = []
    pig_id_column_seen = 0
    for header in headers:
        normalized = _normalize(header)
        if normalized == "scan":
            values.append(_next_scan_number(sheet))
        elif normalized == "acqusitiondate" or normalized == "acquisitiondate":
            values.append(_format_date(getattr(dataset, "StudyDate", "")))
        elif normalized == "acquisitiontime":
            values.append(_format_time(getattr(dataset, "StudyTime", "")))
        elif normalized == "pigid":
            pig_id_column_seen += 1
            values.append(pig_id if pig_id_column_seen == 1 else "")
        elif normalized == "pigtp":
            values.append(pig_tp)
        elif normalized in PDF_HEADERS:
            values.append(pdf_path.name)
        elif normalized == "scanid":
            values.append(archive_path_for_folder(study_folder).stem)
        elif normalized == "patientidmanualfield":
            values.append(_display(getattr(dataset, "PatientID", "")))
        elif normalized in FOLDER_HEADERS:
            values.append(str(study_folder))
        elif normalized in ZIP_HEADERS:
            values.append(archive_path_for_folder(study_folder).name)
        else:
            values.append(_dicom_value_for_header(header, dataset))
    return values


def parse_pig_fields(dataset: Dataset) -> tuple[str, str]:
    """Extract PigID and PigTP from PatientID/PatientName when encoded there."""

    candidates = [getattr(dataset, "PatientID", ""), getattr(dataset, "PatientName", "")]
    pig_id = ""
    pig_tp = ""
    for candidate in candidates:
        text = str(candidate)
        if not pig_id and (match := PIG_ID_PATTERN.search(text)):
            pig_id = match.group(0).upper()
        if not pig_tp and (match := PIG_TP_PATTERN.search(text)):
            pig_tp = match.group(0).upper()
        if not pig_tp and BASELINE_PATTERN.search(text):
            pig_tp = "TP1"
        if not pig_tp and SEVENTY_TWO_HOUR_PATTERN.search(text):
            pig_tp = "TP2"
        if pig_id and pig_tp:
            break
    return pig_id, pig_tp


def unique_key(headers: list[str], row_values: list[Any]) -> tuple[str, ...] | None:
    """Build a stable row uniqueness key from available columns."""

    by_name = {_normalize(header): str(value or "") for header, value in zip(headers, row_values)}
    for name in ("studyinstanceuid", "studyuid0020000d", "studyuid"):
        value = by_name.get(name, "")
        if value:
            return ("StudyInstanceUID", value)
    patient = by_name.get("patientid", "")
    date = by_name.get("studydate", "")
    time = by_name.get("studytime", "")
    if patient or date or time:
        return ("PatientStudy", patient, date, time)
    folder = by_name.get("folderpath", "") or by_name.get("studyfolder", "") or by_name.get("folder", "")
    if folder:
        return ("Folder", folder)
    return None


def _headers(sheet: Worksheet) -> list[str]:
    return [str(cell.value).strip() for cell in sheet[1] if cell.value not in (None, "")]


def _existing_keys(sheet: Worksheet, headers: list[str]) -> set[tuple[str, ...]]:
    keys: set[tuple[str, ...]] = set()
    for row in sheet.iter_rows(min_row=2, max_col=len(headers), values_only=True):
        key = unique_key(headers, list(row))
        if key:
            keys.add(key)
    return keys


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).lower())


def _dicom_value_for_header(header: str, dataset: Dataset) -> str:
    keyword = _keyword_from_header(header)
    if keyword:
        return _display(getattr(dataset, keyword, ""))
    return ""


def _keyword_from_header(header: str) -> str:
    text = str(header).strip()
    compact = _normalize(text)
    aliases = {
        "studyuid": "StudyInstanceUID",
        "studyuid0020000d": "StudyInstanceUID",
        "seriesuid": "SeriesInstanceUID",
        "patientid": "PatientID",
        "patientname": "PatientName",
        "patientidmanualfield": "PatientID",
        "acqusitiondate": "StudyDate",
        "acquisitiondate": "StudyDate",
        "acquisitiontime": "StudyTime",
        "scanid": "StudyDescription",
    }
    if compact in aliases:
        return aliases[compact]
    if tag_for_keyword(text):
        return text
    match = re.search(r"\(?([0-9a-fA-F]{4})\s*,?\s*([0-9a-fA-F]{4})\)?", text)
    if match:
        try:
            return keyword_for_tag(Tag(int(match.group(1), 16), int(match.group(2), 16))) or ""
        except Exception:
            return ""
    return ""


def _display(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, (MultiValue, list, tuple)):
        return " x ".join(_display(item) for item in value)
    return str(value)


def _next_scan_number(sheet: Worksheet | None) -> int | str:
    if sheet is None or sheet.max_row < 2:
        return 1
    values = []
    for row in sheet.iter_rows(min_row=2, min_col=1, max_col=1, values_only=True):
        try:
            values.append(int(row[0]))
        except (TypeError, ValueError):
            continue
    return max(values, default=0) + 1


def _format_date(value: Any) -> str:
    text = str(value or "")
    if len(text) == 8 and text.isdigit():
        return f"{text[4:6]}.{text[6:8]}.{text[:4]}"
    return text


def _format_time(value: Any) -> str:
    text = str(value or "")
    if len(text) >= 4 and text[:4].isdigit():
        return f"{int(text[:2])}:{text[2:4]}"
    return text


def archive_path_for_folder(study_folder: Path) -> Path:
    """Return the sibling zip path matching the study folder name."""

    return study_folder.parent / f"{study_folder.name}.zip"


def _style_archive_cell(
    sheet: Worksheet,
    headers: list[str],
    row_index: int,
    workbook_path: Path,
    study_folder: Path,
) -> None:
    archive_path = archive_path_for_folder(study_folder)
    for col_index, header in enumerate(headers, start=1):
        if _normalize(header) not in ZIP_HEADERS:
            continue
        cell = sheet.cell(row=row_index, column=col_index)
        cell.value = "Open DICOM.zip"
        cell.hyperlink = pdf_hyperlink_target(workbook_path, archive_path)
        cell.style = "Hyperlink"


def _style_pdf_cell(
    sheet: Worksheet,
    headers: list[str],
    row_index: int,
    workbook_path: Path,
    pdf_path: Path,
    embed_pdfs: bool,
) -> None:
    for col_index, header in enumerate(headers, start=1):
        if _normalize(header) not in PDF_HEADERS:
            continue
        cell = sheet.cell(row=row_index, column=col_index)
        cell.value = "Open PDF" if embed_pdfs else pdf_path.name
        cell.hyperlink = pdf_hyperlink_target(workbook_path, pdf_path)
        cell.style = "Hyperlink"


def pdf_hyperlink_target(workbook_path: Path, pdf_path: Path) -> str:
    """Return a workbook-portable PDF hyperlink target when possible."""

    try:
        return str(pdf_path.resolve().relative_to(workbook_path.resolve().parent))
    except ValueError:
        try:
            return str(pdf_path.resolve().relative_to(Path.cwd().resolve()))
        except ValueError:
            return str(pdf_path.resolve())


def _autosize_columns(sheet: Worksheet) -> None:
    for column in sheet.columns:
        letter = column[0].column_letter
        width = max(len(str(cell.value or "")) for cell in column[:100])
        sheet.column_dimensions[letter].width = min(max(width + 2, 10), 48)


def sort_sheet_by_acquisition_datetime(sheet: Worksheet) -> None:
    """Sort data rows by acquisition date and time ascending."""

    headers = _headers(sheet)
    if sheet.max_row <= 2 or not headers:
        return
    date_index = _column_index(headers, {"acqusitiondate", "acquisitiondate"})
    time_index = _column_index(headers, {"acquisitiontime"})
    if date_index is None and time_index is None:
        return
    rows = [_row_snapshot(sheet, row_index, len(headers)) for row_index in range(2, sheet.max_row + 1)]
    rows.sort(key=lambda row: _sort_key(row, date_index, time_index))
    for offset, row in enumerate(rows, start=2):
        _restore_row(sheet, offset, row)


def _column_index(headers: list[str], names: set[str]) -> int | None:
    for index, header in enumerate(headers):
        if _normalize(header) in names:
            return index
    return None


def _row_snapshot(sheet: Worksheet, row_index: int, width: int) -> list[tuple[Any, str | None, str]]:
    snapshot = []
    for column_index in range(1, width + 1):
        cell = sheet.cell(row=row_index, column=column_index)
        hyperlink = cell.hyperlink.target if cell.hyperlink else None
        snapshot.append((cell.value, hyperlink, cell.style))
    return snapshot


def _restore_row(sheet: Worksheet, row_index: int, row: list[tuple[Any, str | None, str]]) -> None:
    for column_index, (value, hyperlink, style) in enumerate(row, start=1):
        cell = sheet.cell(row=row_index, column=column_index)
        cell.value = value
        cell.style = style
        cell.hyperlink = hyperlink


def _sort_key(
    row: list[tuple[Any, str | None, str]],
    date_index: int | None,
    time_index: int | None,
) -> tuple[datetime, str]:
    date_text = str(row[date_index][0] or "") if date_index is not None else ""
    time_text = str(row[time_index][0] or "") if time_index is not None else ""
    parsed = _parse_datetime(date_text, time_text)
    fallback = f"{date_text} {time_text}"
    return parsed, fallback


def _parse_datetime(date_text: str, time_text: str) -> datetime:
    for date_format in ("%m.%d.%Y", "%m/%d/%Y", "%Y%m%d", "%Y-%m-%d"):
        try:
            date_part = datetime.strptime(date_text, date_format)
            break
        except ValueError:
            continue
    else:
        return datetime.max
    normalized_time = time_text.strip()
    for time_format in ("%H:%M", "%H:%M:%S", "%I:%M %p"):
        try:
            time_part = datetime.strptime(normalized_time, time_format)
            return date_part.replace(hour=time_part.hour, minute=time_part.minute, second=time_part.second)
        except ValueError:
            continue
    return date_part
