"""
PDF Estimate Generation for Just Jon Handyman Services
Uses ReportLab. Layout mirrors the business's own "Work Estimate" template
(plain white header, simple 2-column charges table, disclaimer/signature
block at the bottom) rather than a generic invoice-style design.
"""
import os
import re
from dataclasses import dataclass
from enum import Enum
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT

from ..models import Estimate
from .job_prep import PHASE_LABELS, PHASE_ORDER

# Company info
COMPANY_NAME = "Just Jon Industries INC."
COMPANY_ADDRESS = "867 Brooke Valley Road, Perth, ON"
COMPANY_HST = "HST# 709114680RT0001"
COMPANY_PHONE = "613-200-9362"
COMPANY_EMAIL = "justjonindustries@gmail.com"

# Theme
THEME_COLOR = colors.HexColor("#1a1a2e")
ACCENT_COLOR = colors.HexColor("#2c5f78")
TEXT_COLOR = colors.HexColor("#333333")
LIGHT_BG = colors.HexColor("#f0f0f0")
BORDER_COLOR = colors.HexColor("#999999")

LOGO_PATH = os.path.join(os.path.dirname(__file__), "justjon_logo.png")


class EstimatePdfVersion(str, Enum):
    """
    FULL is for internal use: the hour breakdown and every charge line.
    CUSTOMER is the short quote: subtotal, HST and total only.
    DETAILED is the itemized quote for the client: every charge line, no hour breakdown.
    """
    FULL = "full"
    CUSTOMER = "customer"
    DETAILED = "detailed"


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


def _line_spacing(version: EstimatePdfVersion) -> LineSpacing:
    return DETAILED_SPACING if version == EstimatePdfVersion.DETAILED else STANDARD_SPACING



def draw_header_footer(canvas, doc):
    """Draw the static company header and footer credit line on every page."""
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

    # --- FOOTER: just the branding credit line, page by page ---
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


def _amount_or_slash(value, currency_sign: str = "$") -> str:
    """Charges table cells show '/' for an unused line instead of $0.00,
    matching the business's own template - every row is always listed."""
    return f"{currency_sign}{value:,.2f}" if value and value > 0 else "/"


BOLD_MARKER = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)


def _rich_text(text: str) -> str:
    """Typed text as ReportLab Paragraph markup.

    Escapes first so a '<' or '&' in a scope cannot break the Paragraph parser, then
    renders **wrapped** text bold and keeps the line breaks the estimator typed.
    """
    markup = BOLD_MARKER.sub(r"<b>\1</b>", escape(text))
    return markup.replace("\r\n", "\n").replace("\n", "<br/>")


def _scaffolding_total(estimate: Estimate):
    return sum(
        (row.rate_per_day * row.quantity for row in estimate.scaffolding_rows), 0
    ) * estimate.travel_days


def _full_charge_lines(estimate: Estimate) -> list[tuple]:
    return [
        ("Labour", estimate.labour_amount),
        ("Kms", estimate.travel_amount),
        ("Materials (before tax)", estimate.materials_amount),
        ("Scaffolding", _scaffolding_total(estimate)),
        ("Tooling / Supplies", estimate.tooling_amount),
        ("Heavy Equipment", estimate.heavy_equipment_amount),
        ("Red Seal Labour", estimate.redseal_amount),
        ("Rental", estimate.rental_amount),
        ("Fuel", estimate.fuel_amount),
        ("Dump Fee", estimate.dump_fee),
        ("Admin Fee", estimate.admin_amount),
        ("Permit Fee", estimate.permits_fee),
        ("Engineering Fee", estimate.engineering_fee),
    ]


def _detailed_charge_lines(estimate: Estimate) -> list[tuple]:
    """The charge lines of the client's own Work Estimate template.

    That template has no Scaffolding or Tooling row, so those appear only when they
    carry an amount; without them the lines would not add up to the subtotal.
    """
    optional_lines = [
        ("Scaffolding", _scaffolding_total(estimate)),
        ("Tooling / Supplies", estimate.tooling_amount),
    ]
    return [
        ("Labour", estimate.labour_amount),
        ("Kms", estimate.travel_amount),
        ("Materials (before tax)", estimate.materials_amount),
        *[(label, amount) for label, amount in optional_lines if amount and amount > 0],
        ("Heavy Equipment", estimate.heavy_equipment_amount),
        ("Red Seal Trades", estimate.redseal_amount),
        ("Rental", estimate.rental_amount),
        ("Fuel", estimate.fuel_amount),
        ("Dump Fee", estimate.dump_fee),
        ("Admin Fee", estimate.admin_amount),
        ("Permit Fee", estimate.permits_fee),
        ("Engineering", estimate.engineering_fee),
    ]


def _customer_charges_rows(estimate: Estimate) -> list[list[str]]:
    if not estimate.include_hst:
        return [["Total", f"${estimate.total:,.2f}"]]
    return [
        ["Subtotal", f"${estimate.subtotal:,.2f}"],
        ["HST (13%)", f"${estimate.hst_amount:,.2f}"],
        ["Total after taxes", f"${estimate.total:,.2f}"],
    ]


def _itemized_charges_rows(charge_lines: list[tuple], estimate: Estimate, currency_sign: str) -> list[list[str]]:
    rows = [["Description", "Amount ($)"]]
    rows.extend([label, _amount_or_slash(amount, currency_sign)] for label, amount in charge_lines)
    rows.append(["Subtotal", f"{currency_sign}{estimate.subtotal:,.2f}"])
    total_label = "Total with HST (13%)" if estimate.include_hst else "Total"
    rows.append([total_label, f"{currency_sign}{estimate.total:,.2f}"])
    return rows


def _charges_table_rows(estimate: Estimate, version: EstimatePdfVersion) -> list[list[str]]:
    """The rows of the charges table.

    The customer copy shows only what the client pays, never how the price is built up.
    The full and detailed copies list every charge line, with '/' for the unused ones.
    """
    if version == EstimatePdfVersion.CUSTOMER:
        return _customer_charges_rows(estimate)
    if version == EstimatePdfVersion.DETAILED:
        return _itemized_charges_rows(_detailed_charge_lines(estimate), estimate, currency_sign="")
    return _itemized_charges_rows(_full_charge_lines(estimate), estimate, currency_sign="$")


def _charges_table(estimate: Estimate, version: EstimatePdfVersion) -> Table:
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (0, -1), 6),
    ]
    if version == EstimatePdfVersion.CUSTOMER:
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
            ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("TOPPADDING", (0, 0), (-1, -1), _line_spacing(version).charges_row_padding),
            ("BOTTOMPADDING", (0, 0), (-1, -1), _line_spacing(version).charges_row_padding),
        ]

    if version == EstimatePdfVersion.DETAILED:
        column_widths = [4.6 * inch, 1.3 * inch]
    else:
        column_widths = [5.0 * inch, 2.0 * inch]
    table = Table(_charges_table_rows(estimate, version), colWidths=column_widths)
    table.setStyle(TableStyle(style))
    return table


def _meta_lines(estimate: Estimate, version: EstimatePdfVersion) -> list[str]:
    """The estimate and client details under the title.

    The detailed copy follows the client's template: no estimate number, and the
    client's email when there is one.
    """
    if estimate.client:
        name = estimate.client.name
        address = estimate.client.address
        phone = estimate.client.phone_number
        email = estimate.client.email
    else:
        name = estimate.client_name_override
        address = estimate.address_override
        phone = None
        email = None

    lines = []
    if version != EstimatePdfVersion.DETAILED:
        lines.append(f"Estimate No: {estimate.estimate_number}")
    lines.append(f"Estimate Date: {estimate.created_date.strftime('%B %d, %Y')}")
    if name:
        lines.append(f"Client: {escape(name)}")
    if address:
        lines.append(f"Address: {escape(address.replace(chr(10), ', '))}")
    if phone:
        lines.append(f"Phone: {escape(phone)}")
    if email and version == EstimatePdfVersion.DETAILED:
        lines.append(f"Email: {escape(email)}")
    return lines


def generate_estimate_pdf(
    estimate: Estimate, version: EstimatePdfVersion = EstimatePdfVersion.FULL
) -> bytes:
    """Generate a PDF estimate and return it as bytes. See EstimatePdfVersion for what each copy shows."""
    buffer = BytesIO()
    spacing = _line_spacing(version)

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=spacing.top_margin,
        bottomMargin=spacing.bottom_margin,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
    )

    elements = []
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "EstimateTitle", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=22, leading=26,
        textColor=colors.black, spaceAfter=spacing.after_title,
    )
    meta_style = ParagraphStyle(
        "Meta", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9.5,
        textColor=TEXT_COLOR, leading=spacing.meta,
    )
    label_style = ParagraphStyle(
        "Label", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=9,
        textColor=TEXT_COLOR, leading=13,
    )
    value_style = ParagraphStyle(
        "Value", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9,
        textColor=TEXT_COLOR, leading=13,
    )
    section_heading = ParagraphStyle(
        "SectionHeading", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=10.5,
        textColor=colors.black, spaceAfter=4, spaceBefore=10, keepWithNext=1,
    )
    phase_heading = ParagraphStyle(
        "PhaseHeading", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=9.5,
        textColor=ACCENT_COLOR, spaceAfter=4, spaceBefore=8, keepWithNext=1,
    )
    task_cell_style = ParagraphStyle(
        "TaskCell", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8.5,
        textColor=TEXT_COLOR, leading=11,
    )
    scope_style = ParagraphStyle(
        "ScopeText", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9,
        textColor=TEXT_COLOR, leading=spacing.scope, spaceAfter=8,
    )
    duration_style = ParagraphStyle(
        "Duration", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9.5,
        textColor=TEXT_COLOR, leading=13, spaceBefore=4, spaceAfter=4,
    )
    footer_note_style = ParagraphStyle(
        "FooterNote", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8.5,
        textColor=TEXT_COLOR, leading=spacing.note, alignment=TA_LEFT,
    )
    change_order_style = ParagraphStyle(
        "ChangeOrder", parent=styles["Normal"],
        fontName="Helvetica", fontSize=8.5,
        textColor=TEXT_COLOR, leading=spacing.note, spaceBefore=10,
    )
    signature_style = ParagraphStyle(
        "Signature", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9.5,
        textColor=TEXT_COLOR, leading=spacing.signature, spaceBefore=6,
    )

    # ==============================
    # 1. TITLE + ESTIMATE META
    # ==============================
    elements.append(Paragraph("Work Estimate", title_style))

    elements.append(Paragraph("<br/>".join(_meta_lines(estimate, version)), meta_style))
    elements.append(Spacer(1, spacing.after_meta))

    # ==============================
    # 2. SCOPE OF WORK
    # ==============================
    if estimate.scope_of_work:
        elements.append(Paragraph("Scope of Work", section_heading))
        elements.append(Paragraph(_rich_text(estimate.scope_of_work), scope_style))

    # ==============================
    # 3. ESTIMATED DURATION
    # ==============================
    if estimate.travel_days > 0:
        day_word = "Day" if estimate.travel_days == 1 else "Days"
        elements.append(Paragraph(
            f"<b>Estimated Duration to Complete:</b> {estimate.travel_days} {day_word}",
            duration_style,
        ))

    # ==============================
    # 4. HOUR BREAKDOWN (full copy only)
    # ==============================
    tasks_by_phase: dict = {phase: [] for phase in PHASE_ORDER}
    for task in sorted(estimate.tasks, key=lambda t: (t.phase, t.sort_order)):
        if task.phase in tasks_by_phase:
            tasks_by_phase[task.phase].append(task)

    if version == EstimatePdfVersion.FULL and any(tasks_by_phase.values()):
        elements.append(Paragraph("Hour Breakdown", section_heading))

        for phase in PHASE_ORDER:
            phase_tasks = tasks_by_phase[phase]
            if not phase_tasks:
                continue

            elements.append(Paragraph(PHASE_LABELS[phase], phase_heading))

            phase_data = [["Task", "Hours", ""]]
            for task in phase_tasks:
                tags = []
                if task.uses_heavy_equipment:
                    tags.append("Heavy equipment")
                if task.uses_redseal:
                    tags.append("Red Seal")
                phase_data.append([
                Paragraph(escape(task.description), task_cell_style),
                f"{task.hours:g}",
                Paragraph(", ".join(tags), task_cell_style),
            ])

            t_phase = Table(phase_data, colWidths=[4.6 * inch, 0.8 * inch, 2.1 * inch], repeatRows=1)
            t_phase.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, BORDER_COLOR),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (0, -1), 6),
            ]))
            elements.append(t_phase)
            elements.append(Spacer(1, 0.1 * inch))

        elements.append(Spacer(1, 0.1 * inch))

    # ==============================
    # 5. CHARGES TABLE
    # ==============================
    elements.append(KeepTogether([_charges_table(estimate, version)]))
    elements.append(Spacer(1, spacing.after_charges))

    # ==============================
    # 6. NOTES
    # ==============================
    if estimate.notes:
        elements.append(KeepTogether([
            Paragraph("<b>Notes</b>", label_style),
            Spacer(1, 4),
            Paragraph(_rich_text(estimate.notes), value_style),
        ]))
        elements.append(Spacer(1, 0.15 * inch))

    # ==============================
    # 7. DISCLAIMER + CHANGE ORDER + SIGNATURES
    # ==============================
    elements.append(KeepTogether([
        Paragraph(
            "This estimate is an approximation and is not guaranteed.<br/>"
            "The estimate is based on information provided from the client regarding project requirements.<br/>"
            "Actual cost may change once all project elements are finalized or negotiated.<br/>"
            "Billable hours are invoiced at end of working week. Estimate valid for 30 days.",
            footer_note_style,
        ),
        Paragraph(
            "Work requested beyond the Scope of Work will be treated as a change order at the "
            "listed labour rate + materials + travel.",
            change_order_style,
        ),
        Paragraph(
            "Customer Approval: _________________________ &nbsp;&nbsp;&nbsp;Date: ____________",
            signature_style,
        ),
        Paragraph(
            "Authorized Signature: _________________________ &nbsp;&nbsp;&nbsp;Date: ____________",
            signature_style,
        ),
    ]))

    doc.build(elements, onFirstPage=draw_header_footer, onLaterPages=draw_header_footer)

    buffer.seek(0)
    return buffer.getvalue()
