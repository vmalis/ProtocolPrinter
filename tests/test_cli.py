"""End-to-end CLI tests."""

from __future__ import annotations

import json
import queue
import zipfile
from pathlib import Path

from dicomprotoprint.cli import main
from dicomprotoprint.gui import (
    ProtocolPrinterApp,
    archive_path_for_folder,
    default_batch_output_folder,
    default_output_path_for_folder,
    discover_batch_folders,
    remove_original_folder,
    zip_input_folder,
)
from dicomprotoprint.launcher import main as launcher_main


def test_cli_generates_pdf_and_json(synthetic_data: Path, tmp_path: Path) -> None:
    pdf_path = tmp_path / "report.pdf"
    json_path = tmp_path / "metadata.json"
    status = main(
        [
            str(synthetic_data),
            "--output",
            str(pdf_path),
            "--json",
            str(json_path),
            "--montage-slices",
            "6",
        ]
    )
    assert status == 0
    assert pdf_path.stat().st_size > 1000
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(payload["series"]) == 3
    assert payload["study"]["fields"]["Patient Name"].startswith("Hidden")


def test_cli_no_images(synthetic_data: Path, tmp_path: Path) -> None:
    pdf_path = tmp_path / "report-no-images.pdf"
    assert main([str(synthetic_data), "-o", str(pdf_path), "--no-images"]) == 0
    assert pdf_path.stat().st_size > 1000


def test_protocolprinter_flag_mode(synthetic_data: Path, tmp_path: Path) -> None:
    pdf_path = tmp_path / "flag-report.pdf"
    status = launcher_main(
        [
            "--input",
            str(synthetic_data),
            "-output",
            str(pdf_path),
            "--no-images",
        ]
    )
    assert status == 0
    assert pdf_path.stat().st_size > 1000


def test_protocolprinter_without_arguments_opens_gui(monkeypatch) -> None:
    launched: list[bool] = []
    monkeypatch.setattr("dicomprotoprint.gui.launch_gui", lambda: launched.append(True))
    assert launcher_main([]) == 0
    assert launched == [True]


def test_gui_always_includes_phi(monkeypatch, tmp_path: Path) -> None:
    captured: list[str] = []

    def fake_cli_main(arguments) -> int:
        captured.extend(arguments)
        return 0

    monkeypatch.setattr("dicomprotoprint.gui.cli_main", fake_cli_main)
    app = object.__new__(ProtocolPrinterApp)
    app.events = queue.Queue()
    app._run_report(tmp_path, tmp_path / "report.pdf")
    assert "--include-phi" in captured


def test_archive_path_preserves_folder_name_with_dots(tmp_path: Path) -> None:
    folder = tmp_path / "study.v1"
    folder.mkdir()
    assert archive_path_for_folder(folder) == tmp_path / "study.v1.zip"
    assert default_output_path_for_folder(folder) == tmp_path / "study.v1.pdf"


def test_choose_input_defaults_output_to_input_folder_name(monkeypatch, tmp_path: Path) -> None:
    selected = tmp_path / "Brain MRI"
    selected.mkdir()
    monkeypatch.setattr("dicomprotoprint.gui.filedialog.askdirectory", lambda title: str(selected))
    app = object.__new__(ProtocolPrinterApp)
    app.batch_mode = type("Value", (), {"get": lambda self: False})()
    app._auto_output_path = True
    app.input_path = type("Value", (), {"set": lambda self, value: setattr(self, "value", value)})()
    app.output_path = type(
        "Value",
        (),
        {
            "value": "",
            "get": lambda self: self.value,
            "set": lambda self, value: setattr(self, "value", value),
        },
    )()
    app._choose_input()
    assert app.output_path.get() == str(tmp_path / "Brain MRI.pdf")


def test_choose_new_input_updates_auto_output(monkeypatch, tmp_path: Path) -> None:
    first = tmp_path / "First Study"
    second = tmp_path / "Second Study"
    first.mkdir()
    second.mkdir()
    choices = iter([str(first), str(second)])
    monkeypatch.setattr("dicomprotoprint.gui.filedialog.askdirectory", lambda title: next(choices))
    app = object.__new__(ProtocolPrinterApp)
    app.batch_mode = type("Value", (), {"get": lambda self: False})()
    app.input_path = type("Value", (), {"set": lambda self, value: setattr(self, "value", value)})()
    app.output_path = type(
        "Value",
        (),
        {
            "value": "",
            "get": lambda self: self.value,
            "set": lambda self, value: setattr(self, "value", value),
        },
    )()
    app._auto_output_path = True
    app._choose_input()
    assert app.output_path.get() == str(tmp_path / "First Study.pdf")
    app._choose_input()
    assert app.output_path.get() == str(tmp_path / "Second Study.pdf")


def test_manual_output_is_preserved_when_input_changes(monkeypatch, tmp_path: Path) -> None:
    selected = tmp_path / "Study"
    selected.mkdir()
    manual = tmp_path / "custom.pdf"
    monkeypatch.setattr("dicomprotoprint.gui.filedialog.askdirectory", lambda title: str(selected))
    app = object.__new__(ProtocolPrinterApp)
    app.batch_mode = type("Value", (), {"get": lambda self: False})()
    app.input_path = type("Value", (), {"set": lambda self, value: setattr(self, "value", value)})()
    app.output_path = type(
        "Value",
        (),
        {
            "value": str(manual),
            "get": lambda self: self.value,
            "set": lambda self, value: setattr(self, "value", value),
        },
    )()
    app._auto_output_path = False
    app._choose_input()
    assert app.output_path.get() == str(manual)


def test_zip_input_folder_and_remove_original(tmp_path: Path) -> None:
    folder = tmp_path / "study"
    nested = folder / "series"
    nested.mkdir(parents=True)
    (nested / "image.dcm").write_text("synthetic", encoding="utf-8")
    archive = zip_input_folder(folder)
    assert archive.exists()
    with zipfile.ZipFile(archive) as zip_file:
        assert "study/series/image.dcm" in zip_file.namelist()
    remove_original_folder(folder)
    assert not folder.exists()


def test_batch_helpers(tmp_path: Path) -> None:
    parent = tmp_path / "Batch"
    parent.mkdir()
    (parent / "Study B").mkdir()
    (parent / "Study A").mkdir()
    output_folder = parent / "reports"
    output_folder.mkdir()
    (parent / "Study B.zip").write_bytes(b"already zipped")
    (parent / "notes.txt").write_text("ignore", encoding="utf-8")
    assert default_batch_output_folder(parent) == parent
    assert discover_batch_folders(parent, exclude=output_folder) == [parent / "Study A"]


def test_gui_archive_options_run_after_success(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[str, Path]] = []

    def fake_cli_main(arguments) -> int:
        return 0

    def fake_zip(folder: Path) -> Path:
        calls.append(("zip", folder))
        return folder.parent / f"{folder.name}.zip"

    def fake_remove(folder: Path) -> None:
        calls.append(("remove", folder))

    monkeypatch.setattr("dicomprotoprint.gui.cli_main", fake_cli_main)
    monkeypatch.setattr("dicomprotoprint.gui.zip_input_folder", fake_zip)
    monkeypatch.setattr("dicomprotoprint.gui.remove_original_folder", fake_remove)
    app = object.__new__(ProtocolPrinterApp)
    app.events = queue.Queue()
    app._run_report(tmp_path, tmp_path / "report.pdf", zip_input=True, remove_after_zip=True)
    assert calls == [("zip", tmp_path), ("remove", tmp_path)]


def test_gui_batch_runs_each_child(monkeypatch, tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    output = tmp_path / "reports"
    study_a = parent / "A"
    study_b = parent / "B"
    study_a.mkdir(parents=True)
    study_b.mkdir()
    calls: list[tuple[Path, Path]] = []
    archives: list[Path] = []

    def fake_run(input_folder: Path, output_pdf: Path, writer) -> int:
        calls.append((input_folder, output_pdf))
        return 0

    def fake_archive(input_folder: Path, zip_input: bool, remove_after_zip: bool, writer) -> None:
        if zip_input:
            archives.append(input_folder)

    monkeypatch.setattr("dicomprotoprint.gui.run_single_report", fake_run)
    monkeypatch.setattr("dicomprotoprint.gui.handle_archive_options", fake_archive)
    app = object.__new__(ProtocolPrinterApp)
    app.events = queue.Queue()
    app._run_report(
        parent,
        output,
        zip_input=True,
        remove_after_zip=False,
        batch_mode=True,
        studies=[study_a, study_b],
    )
    assert calls == [(study_a, output / "A.pdf"), (study_b, output / "B.pdf")]
    assert archives == [study_a, study_b]
