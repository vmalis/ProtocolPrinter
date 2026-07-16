"""Spreadsheet export tests."""

from __future__ import annotations

from pathlib import Path

import pydicom
from openpyxl import Workbook, load_workbook

from dicomprotoprint.spreadsheet import (
    DEFAULT_HEADERS,
    parse_pig_fields,
    pdf_hyperlink_target,
    sort_sheet_by_acquisition_datetime,
    update_spreadsheet,
)


def _set_patient_id(study_folder: Path, patient_id: str) -> None:
    for path in study_folder.rglob("*.dcm"):
        dataset = pydicom.dcmread(path)
        dataset.PatientID = patient_id
        dataset.PatientName = "260612-YP3TP2-P9996-B-S"
        dataset.save_as(path)


def test_spreadsheet_populates_headers_and_pdf_link(synthetic_data: Path, tmp_path: Path) -> None:
    _set_patient_id(synthetic_data, "260612-YP3TP2-P9996-B-S")
    workbook_path = tmp_path / "masterSheet.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(DEFAULT_HEADERS)
    workbook.save(workbook_path)
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF")

    result = update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)], embed_pdfs=True, pig_study=True)

    assert result.appended == 1
    saved = load_workbook(workbook_path)
    headers = [saved.active.cell(row=1, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    row = [saved.active.cell(row=2, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    assert headers == DEFAULT_HEADERS
    assert row[0] == "01.15.2026"
    assert row[1] == "10:15"
    assert row[2] == "YP03"
    assert row[3] == "TP02"
    assert row[4] == "72hr"
    assert row[5] == synthetic_data.name
    assert row[6] == "260612-YP3TP2-P9996-B-S"
    assert str(row[7]).startswith("1.")
    assert row[8] == "Open DICOM.zip"
    assert saved.active.cell(row=2, column=9).hyperlink.target == f"{synthetic_data.name}.zip"
    assert row[9] == "Open PDF"
    assert saved.active.cell(row=2, column=10).hyperlink.target == "report.pdf"


def test_spreadsheet_leaves_pig_fields_blank_without_pig_study(synthetic_data: Path, tmp_path: Path) -> None:
    _set_patient_id(synthetic_data, "260612-YP3TP2-P9996-B-S")
    workbook_path = tmp_path / "masterSheet.xlsx"
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF")

    update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)])

    saved = load_workbook(workbook_path)
    row = [saved.active.cell(row=2, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    assert row[2] is None
    assert row[3] is None
    assert row[4] is None


def test_spreadsheet_migrates_duplicate_pig_id_header(synthetic_data: Path, tmp_path: Path) -> None:
    _set_patient_id(synthetic_data, "260612-YP3TP2-P9996-B-S")
    workbook_path = tmp_path / "oldMaster.xlsx"
    old_headers = [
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
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(old_headers)
    workbook.save(workbook_path)
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF")

    update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)], pig_study=True)

    saved = load_workbook(workbook_path)
    headers = [saved.active.cell(row=1, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    row = [saved.active.cell(row=2, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    assert headers == DEFAULT_HEADERS
    assert row[2:5] == ["YP03", "TP02", "72hr"]


def test_spreadsheet_skips_duplicate_study_uid(synthetic_data: Path, tmp_path: Path) -> None:
    workbook_path = tmp_path / "masterSheet.xlsx"
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF")
    first = update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)])
    second = update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)])
    assert first.appended == 1
    assert second.appended == 0
    assert second.skipped_existing == 1


def test_pdf_hyperlink_target_prefers_relative_paths(tmp_path: Path) -> None:
    workbook_path = tmp_path / "masterSheet.xlsx"
    same_folder_pdf = tmp_path / "Study One.pdf"
    nested_pdf = tmp_path / "reports" / "Study Two.pdf"
    assert pdf_hyperlink_target(workbook_path, same_folder_pdf) == "Study One.pdf"
    assert pdf_hyperlink_target(workbook_path, nested_pdf) == "reports/Study Two.pdf"


def test_created_spreadsheet_uses_master_sheet_headers(synthetic_data: Path, tmp_path: Path) -> None:
    workbook_path = tmp_path / "newMaster.xlsx"
    pdf_path = tmp_path / "report.pdf"
    pdf_path.write_bytes(b"%PDF")
    update_spreadsheet(workbook_path, [(synthetic_data, pdf_path)])
    saved = load_workbook(workbook_path)
    headers = [saved.active.cell(row=1, column=column).value for column in range(1, len(DEFAULT_HEADERS) + 1)]
    assert headers == DEFAULT_HEADERS


def test_pig_fields_search_yp_and_tp_independently() -> None:
    dataset = pydicom.Dataset()
    dataset.PatientID = "prefix--TP12--something"
    dataset.PatientName = "animal YP7 other words"
    assert parse_pig_fields(dataset) == ("YP07", "TP12", "")


def test_pig_tp_inferred_from_time_point_labels() -> None:
    dataset = pydicom.Dataset()
    dataset.PatientID = "scan-YP9-baseline"
    dataset.PatientName = ""
    assert parse_pig_fields(dataset) == ("YP09", "TP01", "Baseline")

    dataset.PatientID = "scan-YP9-72HRS"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72hr"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72hours"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72HR"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72HRs"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72huors"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-YP9-72hrs"
    assert parse_pig_fields(dataset) == ("YP09", "TP02", "72hr")

    dataset.PatientID = "scan-yp9-30DAYS"
    assert parse_pig_fields(dataset) == ("YP09", "TP03", "30 days")

    dataset.PatientID = "scan-yp9-30day"
    assert parse_pig_fields(dataset) == ("YP09", "TP03", "30 days")

    dataset.PatientID = "scan-yp9-30DAYs"
    assert parse_pig_fields(dataset) == ("YP09", "TP03", "30 days")

    dataset.PatientID = "scan-yp9-30dAYs"
    assert parse_pig_fields(dataset) == ("YP09", "TP03", "30 days")

    dataset.PatientID = "scan-yp9-30dyas"
    assert parse_pig_fields(dataset) == ("YP09", "TP03", "30 days")

    dataset.PatientID = "scan-YP9-60day"
    assert parse_pig_fields(dataset) == ("YP09", "TP04", "60 days")

    dataset.PatientID = "scan-YP9-60das"
    assert parse_pig_fields(dataset) == ("YP09", "TP04", "60 days")

    dataset.PatientID = "scan-YP9-90 d"
    assert parse_pig_fields(dataset) == ("YP09", "TP05", "90 days")

    dataset.PatientID = "scan-YP9-90dys"
    assert parse_pig_fields(dataset) == ("YP09", "TP05", "90 days")

    dataset.PatientID = "scan-yp9-basline"
    assert parse_pig_fields(dataset) == ("YP09", "TP01", "Baseline")

    dataset.PatientID = "scan-yp9-Baselne"
    assert parse_pig_fields(dataset) == ("YP09", "TP01", "Baseline")

    dataset.PatientID = "scan-yp9-Baselin"
    assert parse_pig_fields(dataset) == ("YP09", "TP01", "Baseline")

    dataset.PatientID = "scan-yp9-Baesline"
    assert parse_pig_fields(dataset) == ("YP09", "TP01", "Baseline")


def test_pig_tp_explicit_value_maps_to_time_point() -> None:
    dataset = pydicom.Dataset()
    dataset.PatientID = "YP9TP5"
    dataset.PatientName = ""
    assert parse_pig_fields(dataset) == ("YP09", "TP05", "90 days")


def test_pig_fields_empty_when_not_encoded(synthetic_data: Path) -> None:
    dataset = pydicom.dcmread(next(synthetic_data.rglob("*.dcm")), stop_before_pixels=True)
    assert parse_pig_fields(dataset) == ("", "", "")


def test_spreadsheet_rows_sort_by_acquisition_datetime(tmp_path: Path) -> None:
    workbook_path = tmp_path / "masterSheet.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(DEFAULT_HEADERS)
    sheet.append(["06.12.2026", "10:11", "", "", "", "late", "late", "uid-late", "Open DICOM.zip", "Open PDF"])
    sheet.cell(row=2, column=9).hyperlink = "late.zip"
    sheet.cell(row=2, column=10).hyperlink = "late.pdf"
    sheet.append(["06.01.2026", "7:36", "", "", "", "early", "early", "uid-early", "Open DICOM.zip", "Open PDF"])
    sheet.cell(row=3, column=9).hyperlink = "early.zip"
    sheet.cell(row=3, column=10).hyperlink = "early.pdf"
    sheet.append(["06.12.2026", "8:36", "", "", "", "middle", "middle", "uid-middle", "Open DICOM.zip", "Open PDF"])
    sheet.cell(row=4, column=9).hyperlink = "middle.zip"
    sheet.cell(row=4, column=10).hyperlink = "middle.pdf"

    sort_sheet_by_acquisition_datetime(sheet)
    workbook.save(workbook_path)
    saved = load_workbook(workbook_path)
    sheet = saved.active

    assert [sheet.cell(row=row, column=6).value for row in range(2, 5)] == [
        "early",
        "middle",
        "late",
    ]
    assert [sheet.cell(row=row, column=10).hyperlink.target for row in range(2, 5)] == [
        "early.pdf",
        "middle.pdf",
        "late.pdf",
    ]
