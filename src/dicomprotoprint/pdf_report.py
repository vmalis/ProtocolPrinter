"""ReportLab PDF report composition."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .metadata import NA, SeriesInfo, StudyInfo

NAVY = colors.HexColor("#15324B")
BLUE = colors.HexColor("#2F6F9F")
PALE_BLUE = colors.HexColor("#EAF3F8")
PALE_GRAY = colors.HexColor("#F5F7F8")
TEXT = colors.HexColor("#263238")


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", parent=styles["Title"], textColor=NAVY, fontSize=20))
    styles.add(ParagraphStyle(name="Section", parent=styles["Heading2"], textColor=NAVY, spaceBefore=8))
    styles.add(ParagraphStyle(name="Subsection", parent=styles["Heading3"], textColor=BLUE, spaceBefore=5))
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=7.5, leading=9))
    styles.add(ParagraphStyle(name="Tiny", parent=styles["BodyText"], fontSize=6.5, leading=7.5))
    styles.add(
        ParagraphStyle(
            name="TinyHeader",
            parent=styles["Tiny"],
            textColor=colors.white,
        )
    )
    styles.add(ParagraphStyle(name="Caption", parent=styles["BodyText"], fontSize=8, alignment=TA_CENTER))
    return styles


def _p(value: object, style) -> Paragraph:
    text = str(value if value not in (None, "") else NA)
    return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), style)


def _table(rows, widths, style, header: bool = False) -> Table:
    table = Table(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CAD5DB")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    start = 1 if header else 0
    if header:
        commands.extend(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ]
        )
    for index in range(start, len(rows)):
        if (index - start) % 2 == 1:
            commands.append(("BACKGROUND", (0, index), (-1, index), PALE_GRAY))
    table.setStyle(TableStyle(commands))
    return table


def _footer(canvas, document, generated: str) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#607D8B"))
    canvas.drawString(
        document.leftMargin,
        0.42 * inch,
        f"DICOMprotoPrint by Vadim Malis 2026 | Generated {generated}",
    )
    canvas.drawRightString(letter[0] - document.rightMargin, 0.42 * inch, f"Page {document.page}")
    canvas.restoreState()


def _metadata_rows(fields: dict[str, str], style) -> list[list[Paragraph]]:
    return [[_p(label, style), _p(value, style)] for label, value in fields.items()]


def _summary_table(series_infos: Iterable[SeriesInfo], images_enabled: bool, styles):
    labels = ["#", "Series", "Protocol", "Sequence", "Plane", "TR\u00a0/\u00a0TE\u00a0/\u00a0TI", "Flip", "Slice", "FOV", "Matrix", "Images"]
    widths = [0.24, 0.95, 0.76, 0.62, 0.45, 0.82, 0.42, 0.45, 0.7, 0.62, 0.47]
    if images_enabled:
        labels.insert(0, "Preview")
        widths.insert(0, 0.58)
    widths = [width * inch for width in widths]
    rows = [[_p(label, styles["TinyHeader"]) for label in labels]]
    for info in series_infos:
        identification = info.fields["Identification"]
        geometry = info.fields["Geometry"]
        timing = info.fields["Timing and Contrast"]
        values = [
            info.number,
            info.description,
            info.protocol,
            identification["Sequence Name"],
            info.plane,
            " / ".join(
                (
                    timing["Repetition Time (TR)"],
                    timing["Echo Time (TE)"],
                    timing["Inversion Time (TI)"],
                )
            ),
            timing["Flip Angle"],
            geometry["Slice Thickness"],
            geometry["Field of View"],
            geometry["Acquisition Matrix"],
            str(info.image_count),
        ]
        cells: list[object] = [_p(value, styles["Tiny"]) for value in values]
        if images_enabled:
            if info.representative_image and info.representative_image.exists():
                cells.insert(0, Image(str(info.representative_image), width=0.45 * inch, height=0.45 * inch))
            else:
                cells.insert(0, _p("Unavailable", styles["Tiny"]))
        rows.append(cells)
    return _table(rows, widths, styles["Tiny"], header=True)


def _preview_block(info: SeriesInfo, styles):
    blocks = []
    if info.representative_image and info.representative_image.exists():
        blocks.extend(
            [
                Image(str(info.representative_image), width=2.35 * inch, height=2.35 * inch),
                _p("Representative image", styles["Caption"]),
            ]
        )
    else:
        blocks.append(_p("Representative image: Preview unavailable", styles["Small"]))
    if info.montage_image and info.montage_image.exists():
        blocks.extend(
            [
                Spacer(1, 5),
                Image(str(info.montage_image), width=4.6 * inch, height=4.6 * inch),
                _p("Montage of selected slices", styles["Caption"]),
            ]
        )
    else:
        blocks.append(_p("Montage of selected slices: Preview unavailable", styles["Small"]))
    return blocks


def build_pdf_report(
    study_info: StudyInfo,
    series_infos: list[SeriesInfo],
    warnings: list[str],
    output_path: Path,
    images_enabled: bool = True,
) -> None:
    """Write a readable MRI protocol PDF with summary and detailed sections."""

    styles = _styles()
    generated = study_info.fields.get("Report Generated", datetime.now().astimezone().isoformat())
    document = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        rightMargin=0.46 * inch,
        leftMargin=0.46 * inch,
        topMargin=0.52 * inch,
        bottomMargin=0.62 * inch,
        title="MRI DICOM Protocol Summary",
        author="DICOMprotoPrint",
    )
    story = [
        _p("MRI DICOM Protocol Summary", styles["ReportTitle"]),
        _p("Study / Dataset Information", styles["Section"]),
        _table(_metadata_rows(study_info.fields, styles["Small"]), [1.72 * inch, 5.26 * inch], styles["Small"]),
    ]
    if warnings:
        story.extend([_p("Warnings", styles["Section"])])
        warning_rows = [[_p(warning, styles["Small"])] for warning in warnings]
        story.append(_table(warning_rows, [6.98 * inch], styles["Small"]))
    story.extend(
        [
            _p("Series Summary", styles["Section"]),
            _summary_table(series_infos, images_enabled, styles),
            PageBreak(),
        ]
    )
    for index, info in enumerate(series_infos):
        story.append(_p(f"Series {info.number}: {info.description}", styles["Section"]))
        story.append(_p(f"SeriesInstanceUID: {info.series_uid}", styles["Small"]))
        if images_enabled:
            story.extend(_preview_block(info, styles))
        for group, fields in info.fields.items():
            story.append(_p(group, styles["Subsection"]))
            story.append(_table(_metadata_rows(fields, styles["Small"]), [2.15 * inch, 4.83 * inch], styles["Small"]))
        if index < len(series_infos) - 1:
            story.append(PageBreak())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.build(
        story,
        onFirstPage=lambda canvas, doc: _footer(canvas, doc, generated),
        onLaterPages=lambda canvas, doc: _footer(canvas, doc, generated),
    )
