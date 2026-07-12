"""Small Tkinter desktop interface for ProtocolPrinter."""

from __future__ import annotations

import contextlib
import queue
import shutil
import threading
from pathlib import Path
from tkinter import BooleanVar, END, DISABLED, NORMAL, StringVar, Tk, filedialog, messagebox
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText

from .cli import main as cli_main
from .spreadsheet import update_spreadsheet


class _QueueWriter:
    """File-like adapter that sends terminal output to the GUI event queue."""

    def __init__(self, events: queue.Queue[tuple[str, object]]) -> None:
        self.events = events

    def write(self, text: str) -> int:
        if text:
            self.events.put(("log", text))
        return len(text)

    def flush(self) -> None:
        return None


class ProtocolPrinterApp:
    """Reusable two-path report generation window."""

    def __init__(self, root: Tk) -> None:
        self.root = root
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.input_path = StringVar()
        self.output_path = StringVar()
        self.zip_input = BooleanVar(value=False)
        self.remove_after_zip = BooleanVar(value=False)
        self.batch_mode = BooleanVar(value=False)
        self.update_sheet = BooleanVar(value=False)
        self.embed_pdfs = BooleanVar(value=False)
        self.pig_study = BooleanVar(value=False)
        self.spreadsheet_path = StringVar()
        self._auto_output_path = True

        root.title("ProtocolPrinter")
        root.geometry("850x700")
        root.minsize(720, 600)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        paths = ttk.Frame(root, padding=14)
        paths.grid(row=0, column=0, sticky="ew")
        paths.columnconfigure(1, weight=1)

        ttk.Label(paths, text="Input folder").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Entry(paths, textvariable=self.input_path).grid(row=0, column=1, sticky="ew")
        ttk.Button(paths, text="Browse...", command=self._choose_input).grid(row=0, column=2, padx=(8, 0))

        self.output_label = ttk.Label(paths, text="Output PDF")
        self.output_label.grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(10, 0))
        self.output_entry = ttk.Entry(paths, textvariable=self.output_path)
        self.output_entry.grid(row=1, column=1, sticky="ew", pady=(10, 0))
        self.output_entry.bind("<KeyRelease>", self._mark_output_manual)
        self.output_button = ttk.Button(paths, text="Browse...", command=self._choose_output)
        self.output_button.grid(
            row=1, column=2, padx=(8, 0), pady=(10, 0)
        )
        ttk.Label(paths, text="Spreadsheet").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=(10, 0))
        self.spreadsheet_entry = ttk.Entry(paths, textvariable=self.spreadsheet_path)
        self.spreadsheet_entry.grid(row=2, column=1, sticky="ew", pady=(10, 0))
        self.spreadsheet_button = ttk.Button(paths, text="Browse...", command=self._choose_spreadsheet)
        self.spreadsheet_button.grid(row=2, column=2, padx=(8, 0), pady=(10, 0))
        self.batch_checkbox = ttk.Checkbutton(
            paths,
            text="Process each child folder inside selected input folder",
            variable=self.batch_mode,
            command=self._sync_batch_mode,
        )
        self.batch_checkbox.grid(row=3, column=1, sticky="w", pady=(12, 0))
        self.zip_checkbox = ttk.Checkbutton(
            paths,
            text="Zip input folder after successful PDF",
            variable=self.zip_input,
            command=self._sync_archive_options,
        )
        self.zip_checkbox.grid(row=4, column=1, sticky="w", pady=(6, 0))
        self.remove_checkbox = ttk.Checkbutton(
            paths,
            text="Remove original folder after zip succeeds",
            variable=self.remove_after_zip,
        )
        self.remove_checkbox.grid(row=5, column=1, sticky="w", pady=(6, 0))
        self.sheet_checkbox = ttk.Checkbutton(
            paths,
            text="Update spreadsheet after successful PDF",
            variable=self.update_sheet,
            command=self._sync_spreadsheet_options,
        )
        self.sheet_checkbox.grid(row=6, column=1, sticky="w", pady=(6, 0))
        self.embed_checkbox = ttk.Checkbutton(
            paths,
            text="Use openable PDF links in spreadsheet",
            variable=self.embed_pdfs,
        )
        self.embed_checkbox.grid(row=7, column=1, sticky="w", pady=(6, 0))
        self.pig_study_checkbox = ttk.Checkbutton(
            paths,
            text="Pig Study (fill YP/TP fields)",
            variable=self.pig_study,
        )
        self.pig_study_checkbox.grid(row=8, column=1, sticky="w", pady=(6, 0))
        self._sync_archive_options()
        self._sync_batch_mode()
        self._sync_spreadsheet_options()

        log_frame = ttk.LabelFrame(root, text="Progress log", padding=10)
        log_frame.grid(row=1, column=0, sticky="nsew", padx=14)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log = ScrolledText(log_frame, wrap="word", height=14, state=DISABLED)
        self.log.grid(row=0, column=0, sticky="nsew")

        controls = ttk.Frame(root, padding=14)
        controls.grid(row=2, column=0, sticky="ew")
        controls.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(controls, mode="indeterminate")
        self.progress.grid(row=0, column=0, sticky="ew")
        self.indicator = ttk.Label(controls, text="Ready", foreground="#546E7A")
        self.indicator.grid(row=0, column=1, padx=12)
        self.generate_button = ttk.Button(controls, text="Generate PDF", command=self._start)
        self.generate_button.grid(row=0, column=2)

        self.root.after(100, self._drain_events)

    def _choose_input(self) -> None:
        title = "Choose folder containing study folders" if self.batch_mode.get() else "Choose MRI DICOM folder"
        selected = filedialog.askdirectory(title=title)
        if not selected:
            return
        self.input_path.set(selected)
        if self._auto_output_path or not self.output_path.get().strip():
            self._set_auto_output_for_input(Path(selected))

    def _choose_output(self) -> None:
        if self.batch_mode.get():
            selected = filedialog.askdirectory(title="Choose output folder for PDFs")
        else:
            selected = filedialog.asksaveasfilename(
                title="Save MRI protocol report",
                defaultextension=".pdf",
                filetypes=[("PDF report", "*.pdf")],
                initialfile="MRI_protocol_summary.pdf",
            )
        if selected:
            self.output_path.set(selected)
            self._auto_output_path = False

    def _choose_spreadsheet(self) -> None:
        selected = filedialog.asksaveasfilename(
            title="Choose or create master spreadsheet",
            defaultextension=".xlsx",
            filetypes=[("Excel workbook", "*.xlsx")],
            initialfile="masterSheet.xlsx",
        )
        if selected:
            self.spreadsheet_path.set(selected)
            self.update_sheet.set(True)
            self._sync_spreadsheet_options()

    def _append_log(self, text: str) -> None:
        self.log.configure(state=NORMAL)
        self.log.insert(END, text)
        self.log.see(END)
        self.log.configure(state=DISABLED)

    def _start(self) -> None:
        input_folder = Path(self.input_path.get().strip()).expanduser()
        output_path = Path(self.output_path.get().strip()).expanduser()
        if not input_folder.is_dir():
            messagebox.showerror("Invalid input", "Choose an existing DICOM input folder.")
            return
        if not output_path.name:
            messagebox.showerror("Invalid output", "Choose an output location.")
            return
        spreadsheet_path = Path(self.spreadsheet_path.get().strip()).expanduser()
        if self.update_sheet.get():
            if not spreadsheet_path.name:
                messagebox.showerror("Invalid spreadsheet", "Choose an Excel spreadsheet path.")
                return
            if spreadsheet_path.suffix.lower() != ".xlsx":
                spreadsheet_path = spreadsheet_path.with_suffix(".xlsx")
                self.spreadsheet_path.set(str(spreadsheet_path))
        if self.batch_mode.get():
            if output_path.suffix.lower() == ".pdf":
                messagebox.showerror("Invalid batch output", "Choose an output folder, not a PDF file, for batch mode.")
                return
            studies = discover_batch_folders(input_folder, exclude=output_path)
            if not studies:
                messagebox.showerror("No studies found", "No child folders were found in the selected input folder.")
                return
            if self.zip_input.get() and self.remove_after_zip.get():
                for study_folder in studies:
                    if _is_relative_to(output_path, study_folder):
                        messagebox.showerror(
                            "Unsafe output location",
                            "Choose an output folder outside the child study folders before removing originals.",
                        )
                        return
            output_path.mkdir(parents=True, exist_ok=True)
        else:
            if output_path.suffix.lower() != ".pdf":
                output_path = output_path.with_suffix(".pdf")
                self.output_path.set(str(output_path))
            studies = [input_folder]

        if (
            not self.batch_mode.get()
            and self.zip_input.get()
            and self.remove_after_zip.get()
            and _is_relative_to(output_path, input_folder)
        ):
            messagebox.showerror(
                "Unsafe output location",
                "Choose an output PDF outside the input folder before removing the original folder.",
            )
            return

        self.generate_button.configure(state=DISABLED)
        self.zip_checkbox.configure(state=DISABLED)
        self.remove_checkbox.configure(state=DISABLED)
        self.batch_checkbox.configure(state=DISABLED)
        self.sheet_checkbox.configure(state=DISABLED)
        self.embed_checkbox.configure(state=DISABLED)
        self.pig_study_checkbox.configure(state=DISABLED)
        self.spreadsheet_button.configure(state=DISABLED)
        self.indicator.configure(text="Working...", foreground="#B26A00")
        self.progress.start(12)
        if self.batch_mode.get():
            self._append_log(f"\nBatch parent folder: {input_folder}\n")
            self._append_log(f"Output folder: {output_path}\n")
            self._append_log(f"Studies queued: {len(studies)}\n")
        else:
            self._append_log(f"\nProcessing: {input_folder}\nOutput: {output_path}\n")
        if self.zip_input.get():
            target_text = "each processed folder" if self.batch_mode.get() else str(archive_path_for_folder(input_folder))
            self._append_log(f"Zip after report: {target_text}\n")
            if self.remove_after_zip.get():
                self._append_log("Remove original folder after zip: enabled\n")
        if self.update_sheet.get():
            self._append_log(f"Spreadsheet update: {spreadsheet_path}\n")
            if self.pig_study.get():
                self._append_log("Pig Study fields: enabled\n")
        worker = threading.Thread(
            target=self._run_report,
            args=(
                input_folder,
                output_path,
                self.zip_input.get(),
                self.remove_after_zip.get(),
                self.batch_mode.get(),
                studies,
                spreadsheet_path if self.update_sheet.get() else None,
                self.embed_pdfs.get(),
                self.pig_study.get(),
            ),
            daemon=True,
        )
        worker.start()

    def _run_report(
        self,
        input_folder: Path,
        output_pdf: Path,
        zip_input: bool = False,
        remove_after_zip: bool = False,
        batch_mode: bool = False,
        studies: list[Path] | None = None,
        spreadsheet_path: Path | None = None,
        embed_pdfs: bool = False,
        pig_study: bool = False,
    ) -> None:
        writer = _QueueWriter(self.events)
        try:
            if batch_mode:
                if studies is None:
                    studies = discover_batch_folders(input_folder)
                status = self._run_batch_reports(
                    studies,
                    output_pdf,
                    zip_input,
                    remove_after_zip,
                    writer,
                    spreadsheet_path,
                    embed_pdfs,
                    pig_study,
                )
            else:
                status = run_single_report(input_folder, output_pdf, writer)
                if status == 0:
                    handle_spreadsheet_update(input_folder, output_pdf, spreadsheet_path, embed_pdfs, pig_study, writer)
                    handle_archive_options(input_folder, zip_input, remove_after_zip, writer)
        except Exception as exc:
            writer.write(f"Unexpected error: {exc}\n")
            status = 5
        self.events.put(("complete", (status, output_pdf, batch_mode)))

    def _run_batch_reports(
        self,
        studies: list[Path],
        output_folder: Path,
        zip_input: bool,
        remove_after_zip: bool,
        writer: _QueueWriter,
        spreadsheet_path: Path | None,
        embed_pdfs: bool,
        pig_study: bool,
    ) -> int:
        failures = 0
        for index, study_folder in enumerate(studies, start=1):
            output_pdf = output_folder / f"{study_folder.name}.pdf"
            writer.write(f"\n[{index}/{len(studies)}] Processing {study_folder}\n")
            status = run_single_report(study_folder, output_pdf, writer)
            if status == 0:
                writer.write(f"[{index}/{len(studies)}] Done: {output_pdf}\n")
                handle_spreadsheet_update(study_folder, output_pdf, spreadsheet_path, embed_pdfs, pig_study, writer)
                handle_archive_options(study_folder, zip_input, remove_after_zip, writer)
            else:
                failures += 1
                writer.write(f"[{index}/{len(studies)}] Failed with exit code {status}: {study_folder}\n")
        if failures:
            writer.write(f"Batch finished with {failures} failed folder(s).\n")
            return 5
        writer.write("Batch finished successfully.\n")
        return 0

    def _drain_events(self) -> None:
        try:
            while True:
                event, payload = self.events.get_nowait()
                if event == "log":
                    self._append_log(str(payload))
                elif event == "complete":
                    status, output_path, batch_mode = payload
                    self.progress.stop()
                    self.generate_button.configure(state=NORMAL)
                    self.zip_checkbox.configure(state=NORMAL)
                    self.batch_checkbox.configure(state=NORMAL)
                    self.sheet_checkbox.configure(state=NORMAL)
                    self.spreadsheet_button.configure(state=NORMAL)
                    self.pig_study_checkbox.configure(state=NORMAL)
                    self._sync_batch_mode()
                    self._sync_archive_options()
                    self._sync_spreadsheet_options()
                    if status == 0:
                        self.indicator.configure(text="Done", foreground="#16833B")
                        if batch_mode:
                            self._append_log(f"Done. Reports saved in {output_path}\n")
                        else:
                            self._append_log(f"Done. Report saved to {output_path}\n")
                    else:
                        self.indicator.configure(text="Failed", foreground="#B3261E")
                        self._append_log(f"Failed with exit code {status}. You can correct the paths and try again.\n")
        except queue.Empty:
            pass
        self.root.after(100, self._drain_events)

    def _sync_archive_options(self) -> None:
        if self.zip_input.get():
            self.remove_checkbox.configure(state=NORMAL)
        else:
            self.remove_after_zip.set(False)
            self.remove_checkbox.configure(state=DISABLED)

    def _sync_spreadsheet_options(self) -> None:
        if self.update_sheet.get():
            self.embed_checkbox.configure(state=NORMAL)
            self.pig_study_checkbox.configure(state=NORMAL)
        else:
            self.embed_pdfs.set(False)
            self.pig_study.set(False)
            self.embed_checkbox.configure(state=DISABLED)
            self.pig_study_checkbox.configure(state=DISABLED)

    def _sync_batch_mode(self) -> None:
        if self.batch_mode.get():
            self.output_label.configure(text="Output folder")
            self.output_button.configure(text="Browse...")
        else:
            self.output_label.configure(text="Output PDF")
            self.output_button.configure(text="Browse...")
        selected = self.input_path.get().strip()
        if selected and (self._auto_output_path or not self.output_path.get().strip()):
            self._set_auto_output_for_input(Path(selected))

    def _set_auto_output_for_input(self, input_folder: Path) -> None:
        if self.batch_mode.get():
            output_path = default_batch_output_folder(input_folder)
        else:
            output_path = default_output_path_for_folder(input_folder)
        self.output_path.set(str(output_path))
        self._auto_output_path = True

    def _mark_output_manual(self, _event=None) -> None:
        self._auto_output_path = False


def archive_path_for_folder(input_folder: Path) -> Path:
    """Return the sibling zip path matching the input folder name."""

    return input_folder.parent / f"{input_folder.name}.zip"


def default_output_path_for_folder(input_folder: Path) -> Path:
    """Return the sibling PDF path matching the input folder name."""

    return input_folder.parent / f"{input_folder.name}.pdf"


def default_batch_output_folder(input_folder: Path) -> Path:
    """Return the default folder for batch PDF output."""

    return input_folder


def discover_batch_folders(parent_folder: Path, exclude: Path | None = None) -> list[Path]:
    """Return immediate child folders to process in batch mode."""

    excluded = exclude.resolve() if exclude is not None else None
    folders = []
    for path in parent_folder.iterdir():
        if not path.is_dir():
            continue
        if excluded is not None and path.resolve() == excluded:
            continue
        if archive_path_for_folder(path).exists():
            continue
        folders.append(path)
    return sorted(folders)


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except ValueError:
        return False
    return True


def zip_input_folder(input_folder: Path) -> Path:
    """Zip the input folder to a sibling archive with the same base name."""

    archive_path = archive_path_for_folder(input_folder)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.exists():
        archive_path.unlink()
    base_name = str(archive_path.with_suffix(""))
    shutil.make_archive(base_name, "zip", root_dir=input_folder.parent, base_dir=input_folder.name)
    return archive_path


def remove_original_folder(input_folder: Path) -> None:
    """Remove the original input folder after archive creation succeeds."""

    if not input_folder.is_dir():
        raise ValueError(f"Input folder is not available for removal: {input_folder}")
    shutil.rmtree(input_folder)


def run_single_report(input_folder: Path, output_pdf: Path, writer: _QueueWriter) -> int:
    """Run one report with GUI defaults."""

    with contextlib.redirect_stdout(writer), contextlib.redirect_stderr(writer):
        return cli_main(
            [
                "--input",
                str(input_folder),
                "--output",
                str(output_pdf),
                "--include-phi",
                "--verbose",
            ]
        )


def handle_archive_options(
    input_folder: Path,
    zip_input: bool,
    remove_after_zip: bool,
    writer: _QueueWriter,
) -> None:
    """Zip and optionally delete a folder after a successful report."""

    if not zip_input:
        return
    archive_path = zip_input_folder(input_folder)
    writer.write(f"Zipped input folder to {archive_path}\n")
    if remove_after_zip:
        remove_original_folder(input_folder)
        writer.write(f"Removed original folder {input_folder}\n")


def handle_spreadsheet_update(
    input_folder: Path,
    output_pdf: Path,
    spreadsheet_path: Path | None,
    embed_pdfs: bool,
    pig_study: bool,
    writer: _QueueWriter,
) -> None:
    """Append one successful study to the selected spreadsheet."""

    if spreadsheet_path is None:
        return
    result = update_spreadsheet(
        spreadsheet_path,
        [(input_folder, output_pdf)],
        embed_pdfs=embed_pdfs,
        pig_study=pig_study,
    )
    writer.write(
        "Spreadsheet update: "
        f"{result.appended} appended, {result.skipped_existing} duplicate skipped, "
        f"{result.skipped_no_header} missing-DICOM skipped\n"
    )


def launch_gui() -> None:
    """Create and run the ProtocolPrinter desktop window."""

    root = Tk()
    ProtocolPrinterApp(root)
    root.mainloop()
