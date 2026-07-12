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
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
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
LINK_BLUE = "#2F6F9F"
FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
FONT_ITALIC = "Helvetica-Oblique"
FONT_BOLD_ITALIC = "Helvetica-BoldOblique"


class _SeriesDestination(Flowable):
    """Invisible target for internal links and PDF outline entries."""

    def __init__(self, key: str, title: str) -> None:
        super().__init__()
        self.key = key
        self.title = title

    def wrap(self, available_width, available_height):
        return 0, 0

    def draw(self) -> None:
        self.canv.bookmarkPage(self.key)
        self.canv.addOutlineEntry(self.title, self.key, level=0, closed=False)


def _register_cmu_fonts() -> None:
    """Use locally installed Computer Modern Unicode fonts when available."""

    global FONT_REGULAR, FONT_BOLD, FONT_ITALIC, FONT_BOLD_ITALIC
    candidates = [
        Path.home() / "Library/Fonts",
        Path("/usr/local/texlive/2021/texmf-dist/fonts/opentype/public/cm-unicode"),
    ]
    font_sets = [
        ("cmunrm.ttf", "cmunbx.ttf", "cmunti.ttf", "cmunbi.ttf"),
        ("cmunrm.otf", "cmunbx.otf", "cmunti.otf", "cmunbi.otf"),
    ]
    for folder in candidates:
        for regular, bold, italic, bold_italic in font_sets:
            paths = [folder / name for name in (regular, bold, italic, bold_italic)]
            if not all(path.exists() for path in paths):
                continue
            pdfmetrics.registerFont(TTFont("CMUSerif", str(paths[0])))
            pdfmetrics.registerFont(TTFont("CMUSerif-Bold", str(paths[1])))
            pdfmetrics.registerFont(TTFont("CMUSerif-Italic", str(paths[2])))
            pdfmetrics.registerFont(TTFont("CMUSerif-BoldItalic", str(paths[3])))
            FONT_REGULAR = "CMUSerif"
            FONT_BOLD = "CMUSerif-Bold"
            FONT_ITALIC = "CMUSerif-Italic"
            FONT_BOLD_ITALIC = "CMUSerif-BoldItalic"
            return


def _styles():
    _register_cmu_fonts()
    styles = getSampleStyleSheet()
    for style_name in ("Normal", "BodyText", "Title", "Heading1", "Heading2", "Heading3"):
        styles[style_name].fontName = FONT_REGULAR if not style_name.startswith("Heading") else FONT_BOLD
    styles["Title"].fontName = FONT_BOLD
    styles.add(
        ParagraphStyle(
            name="ReportTitle",
            parent=styles["Title"],
            textColor=NAVY,
            fontName=FONT_BOLD,
            fontSize=20,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Section",
            parent=styles["Heading2"],
            textColor=NAVY,
            fontName=FONT_BOLD,
            spaceBefore=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Subsection",
            parent=styles["Heading3"],
            textColor=BLUE,
            fontName=FONT_BOLD_ITALIC,
            spaceBefore=5,
        )
    )
    styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontName=FONT_REGULAR, fontSize=7.5, leading=9))
    styles.add(ParagraphStyle(name="Tiny", parent=styles["BodyText"], fontName=FONT_REGULAR, fontSize=6.5, leading=7.5))
    styles.add(
        ParagraphStyle(
            name="TinyHeader",
            parent=styles["Tiny"],
            fontName=FONT_BOLD,
            textColor=colors.white,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Caption",
            parent=styles["BodyText"],
            fontName=FONT_REGULAR,
            fontSize=8,
            alignment=TA_CENTER,
        )
    )
    return styles


def _escape(value: object) -> str:
    text = str(value if value not in (None, "") else NA)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _p(value: object, style) -> Paragraph:
    return Paragraph(_escape(value), style)


def _linked_p(value: object, anchor: str, style) -> Paragraph:
    return Paragraph(f'<link href="#{anchor}" color="{LINK_BLUE}">{_escape(value)}</link>', style)


def _table(rows, widths, style, header: bool = False, extra_commands: list[tuple] | None = None) -> Table:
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
    if extra_commands:
        commands.extend(extra_commands)
    table.setStyle(TableStyle(commands))
    return table


def _footer(canvas, document, generated: str) -> None:
    canvas.saveState()
    _register_cmu_fonts()
    canvas.setFont(FONT_REGULAR, 7)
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


def _series_anchor(index: int) -> str:
    return f"series_{index}"


def _series_title(info: SeriesInfo) -> str:
    return f"Series {info.number}: {info.description}"


def _summary_table(series_infos: Iterable[SeriesInfo], images_enabled: bool, styles):
    labels = ["#", "Series", "Protocol", "Sequence", "Plane", "TR\u00a0/\u00a0TE\u00a0/\u00a0TI", "Flip", "Slice", "FOV", "Matrix", "Images"]
    widths = [0.24, 0.95, 0.76, 0.62, 0.45, 0.82, 0.42, 0.45, 0.7, 0.62, 0.47]
    if images_enabled:
        labels.insert(0, "Preview")
        widths.insert(0, 0.58)
    widths = [width * inch for width in widths]
    rows = [[_p(label, styles["TinyHeader"]) for label in labels]]
    link_commands = []
    for index, info in enumerate(series_infos, start=1):
        anchor = _series_anchor(index)
        identification = info.fields["Identification"]
        geometry = info.fields["Geometry"]
        timing = info.fields["Timing and Contrast"]
        values = [
            _linked_p(info.number, anchor, styles["Tiny"]),
            _linked_p(info.description, anchor, styles["Tiny"]),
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
        cells: list[object] = [
            value if isinstance(value, Paragraph) else _p(value, styles["Tiny"])
            for value in values
        ]
        row_index = len(rows)
        if images_enabled:
            if info.representative_image and info.representative_image.exists():
                cells.insert(0, Image(str(info.representative_image), width=0.45 * inch, height=0.45 * inch))
            else:
                cells.insert(0, _p("Unavailable", styles["Tiny"]))
            link_commands.append(("HREF", (0, row_index), (0, row_index), f"#{anchor}"))
        rows.append(cells)
    return _table(rows, widths, styles["Tiny"], header=True, extra_commands=link_commands)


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
    story.extend(
        [
            _p("Series Summary", styles["Section"]),
            _summary_table(series_infos, images_enabled, styles),
            PageBreak(),
        ]
    )
    for index, info in enumerate(series_infos):
        story.append(_SeriesDestination(_series_anchor(index + 1), _series_title(info)))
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
