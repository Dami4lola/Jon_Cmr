"""
The shared pieces of the business's "Work Estimate" layout, used by the estimate and
invoice PDFs: a plain white header with the company details and logo, a simple
two-column charges table, and the paragraph styles around it.
"""
import os
import re
from dataclasses import dataclass
from types import SimpleNamespace
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT

COMPANY_NAME = "Just Jon Industries INC."
COMPANY_ADDRESS = "867 Brooke Valley Road, Perth, ON"
COMPANY_HST = "HST# 709114680RT0001"
COMPANY_PHONE = "613-200-9362"
COMPANY_EMAIL = "justjonindustries@gmail.com"

THEME_COLOR = colors.HexColor("#1a1a2e")
ACCENT_COLOR = colors.HexColor("#2c5f78")
TEXT_COLOR = colors.HexColor("#333333")
LIGHT_BG = colors.HexColor("#f0f0f0")
BORDER_COLOR = colors.HexColor("#999999")

LOGO_PATH = os.path.join(os.path.dirname(__file__), "justjon_logo.png")


@dataclass(frozen=True)
class LineSpacing:
    top_margin: float
    bottom_margin: float
    after_title: float
    meta: float
    after_meta: float
    scope: float
    charges_row_padding: float
    after_charges: float
    note: float
    signature: float


STANDARD_SPACING = LineSpacing(
    top_margin=1.5 * inch, bottom_margin=0.75 * inch, after_title=10, meta=15, after_meta=0.2 * inch,
    scope=14, charges_row_padding=6, after_charges=0.25 * inch, note=13, signature=20,
)
# The client's Work Estimate template is set tighter, so a typical job fits on one page
# with the charges table and signatures kept whole.
DETAILED_SPACING = LineSpacing(
    top_margin=1.35 * inch, bottom_margin=0.55 * inch, after_title=4, meta=11.5, after_meta=8,
    scope=11.5, charges_row_padding=4, after_charges=10, note=11.5, signature=16,
)


def draw_header_footer(canvas, doc, footer_lines: tuple[str, ...] = ()):
    """Draw the static company header, any footer lines and the credit line on every page."""
    canvas.saveState()
    page_width, page_height = letter

    left_x = 0.5 * inch
    top_y = page_height - 0.6 * inch

    canvas.setFillColor(TEXT_COLOR)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(left_x, top_y, COMPANY_NAME)

    canvas.setFont("Helvetica", 9)
    canvas.drawString(left_x, top_y - 14, COMPANY_ADDRESS)
    canvas.drawString(left_x, top_y - 26, COMPANY_HST)
    canvas.drawString(left_x, top_y - 38, COMPANY_PHONE)
    canvas.drawString(left_x, top_y - 50, COMPANY_EMAIL)

    right_x = page_width - 0.5 * inch
    if os.path.exists(LOGO_PATH):
        try:
            canvas.drawImage(
                LOGO_PATH,
                right_x - 1.6 * inch,
                page_height - 1.5 * inch,
                width=1.6 * inch,
                height=1.15 * inch,
                preserveAspectRatio=True,
                anchor="n",
                mask="auto",
            )
        except Exception:
            _draw_logo_text(canvas, right_x, top_y)
    else:
        _draw_logo_text(canvas, right_x, top_y)

    if footer_lines:
        canvas.setFillColor(TEXT_COLOR)
        canvas.setFont("Helvetica", 8)
        for i, line in enumerate(footer_lines):
            canvas.drawString(left_x, 0.62 * inch - 12 * i, line)

    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#999999"))
    canvas.drawRightString(right_x, 0.35 * inch, "Powered by OBATEK")

    canvas.restoreState()


def _draw_logo_text(canvas, right_x, top_y):
    """Fallback: draw company name as styled text instead of logo image."""
    canvas.setFont("Helvetica-Bold", 14)
    canvas.setFillColor(ACCENT_COLOR)
    canvas.drawRightString(right_x, top_y - 10, "Just Jon")
    canvas.setFont("Helvetica", 10)
    canvas.drawRightString(right_x, top_y - 26, "Handyman Services")


def amount_or_slash(value, currency_sign: str = "$") -> str:
    """Charges table cells show '/' for an unused line instead of $0.00,
    matching the business's own template - every row is always listed."""
    return f"{currency_sign}{value:,.2f}" if value and value > 0 else "/"


BOLD_MARKER = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)


def rich_text(text: str) -> str:
    """Typed text as ReportLab Paragraph markup.

    Escapes first so a '<' or '&' in a scope cannot break the Paragraph parser, then
    renders **wrapped** text bold and keeps the line breaks that were typed.
    """
    markup = BOLD_MARKER.sub(r"<b>\1</b>", escape(text))
    return markup.replace("\r\n", "\n").replace("\n", "<br/>")


def charges_table(
    rows: list[list[str]],
    *,
    totals_only: bool,
    row_padding: float,
    column_widths: list[float],
    total_rows: int = 2,
) -> Table:
    """
    The two-column charges table. A totals-only table (the customer copy) is set larger
    with the last row highlighted; an itemized one has a header row and its last
    total_rows rows in bold.
    """
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (0, -1), 6),
    ]
    if totals_only:
        style += [
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("BACKGROUND", (0, -1), (-1, -1), LIGHT_BG),
        ]
    else:
        style += [
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, -total_rows), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), row_padding),
            ("BOTTOMPADDING", (0, 0), (-1, -1), row_padding),
        ]

    table = Table(rows, colWidths=column_widths)
    table.setStyle(TableStyle(style))
    return table


def document_styles(spacing: LineSpacing) -> SimpleNamespace:
    """The paragraph styles of the Work Estimate layout at the given spacing."""
    styles = getSampleStyleSheet()
    return SimpleNamespace(
        title=ParagraphStyle(
            "DocumentTitle", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=22, leading=26,
            textColor=colors.black, spaceAfter=spacing.after_title,
        ),
        meta=ParagraphStyle(
            "Meta", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9.5,
            textColor=TEXT_COLOR, leading=spacing.meta,
        ),
        label=ParagraphStyle(
            "Label", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=9,
            textColor=TEXT_COLOR, leading=13,
        ),
        value=ParagraphStyle(
            "Value", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9,
            textColor=TEXT_COLOR, leading=13,
        ),
        section_heading=ParagraphStyle(
            "SectionHeading", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=10.5,
            textColor=colors.black, spaceAfter=4, spaceBefore=10, keepWithNext=1,
        ),
        phase_heading=ParagraphStyle(
            "PhaseHeading", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=9.5,
            textColor=ACCENT_COLOR, spaceAfter=4, spaceBefore=8, keepWithNext=1,
        ),
        task_cell=ParagraphStyle(
            "TaskCell", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8.5,
            textColor=TEXT_COLOR, leading=11,
        ),
        scope=ParagraphStyle(
            "ScopeText", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9,
            textColor=TEXT_COLOR, leading=spacing.scope, spaceAfter=8,
        ),
        duration=ParagraphStyle(
            "Duration", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9.5,
            textColor=TEXT_COLOR, leading=13, spaceBefore=4, spaceAfter=4,
        ),
        footer_note=ParagraphStyle(
            "FooterNote", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8.5,
            textColor=TEXT_COLOR, leading=spacing.note, alignment=TA_LEFT,
        ),
        change_order=ParagraphStyle(
            "ChangeOrder", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8.5,
            textColor=TEXT_COLOR, leading=spacing.note, spaceBefore=10,
        ),
        signature=ParagraphStyle(
            "Signature", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9.5,
            textColor=TEXT_COLOR, leading=spacing.signature, spaceBefore=6,
        ),
    )


def hours_table(rows: list[list], column_widths: list[float]) -> Table:
    """A breakdown of hours (estimate tasks, invoice timesheets) under a phase or section heading."""
    table = Table(rows, colWidths=column_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, BORDER_COLOR),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (0, -1), 6),
    ]))
    return table
