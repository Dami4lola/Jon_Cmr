"""
PDF estimate generation, in the company's branding.
Uses ReportLab. Layout mirrors the business's own "Work Estimate" template
(plain white header, simple 2-column charges table, disclaimer/signature
block at the bottom) rather than a generic invoice-style design.
"""
from enum import Enum
from functools import partial
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Table, Paragraph, Spacer

from ..models import Estimate
from .branding import CompanyBranding
from .job_prep import PHASE_LABELS, PHASE_ORDER
from .work_document_pdf import (
    DETAILED_SPACING,
    STANDARD_SPACING,
    LineSpacing,
    amount_or_slash,
    charges_table,
    document_styles,
    draw_header_footer,
    hours_table,
    rich_text,
)


class EstimatePdfVersion(str, Enum):
    """
    FULL is for internal use: the hour breakdown and every charge line.
    CUSTOMER is the short quote: subtotal, HST and total only.
    DETAILED is the itemized quote for the client: every charge line, no hour breakdown.
    """
    FULL = "full"
    CUSTOMER = "customer"
    DETAILED = "detailed"


def _line_spacing(version: EstimatePdfVersion) -> LineSpacing:
    return DETAILED_SPACING if version == EstimatePdfVersion.DETAILED else STANDARD_SPACING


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
    rows.extend([label, amount_or_slash(amount, currency_sign)] for label, amount in charge_lines)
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
    if version == EstimatePdfVersion.DETAILED:
        column_widths = [4.6 * inch, 1.3 * inch]
    else:
        column_widths = [5.0 * inch, 2.0 * inch]
    return charges_table(
        _charges_table_rows(estimate, version),
        totals_only=version == EstimatePdfVersion.CUSTOMER,
        row_padding=_line_spacing(version).charges_row_padding,
        column_widths=column_widths,
    )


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
    estimate: Estimate, version: EstimatePdfVersion = EstimatePdfVersion.FULL, *, branding: CompanyBranding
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
    styles = document_styles(spacing)

    # ==============================
    # 1. TITLE + ESTIMATE META
    # ==============================
    elements.append(Paragraph("Work Estimate", styles.title))

    elements.append(Paragraph("<br/>".join(_meta_lines(estimate, version)), styles.meta))
    elements.append(Spacer(1, spacing.after_meta))

    # ==============================
    # 2. SCOPE OF WORK
    # ==============================
    if estimate.scope_of_work:
        elements.append(Paragraph("Scope of Work", styles.section_heading))
        elements.append(Paragraph(rich_text(estimate.scope_of_work), styles.scope))

    # ==============================
    # 3. ESTIMATED DURATION
    # ==============================
    if estimate.travel_days > 0:
        day_word = "Day" if estimate.travel_days == 1 else "Days"
        elements.append(Paragraph(
            f"<b>Estimated Duration to Complete:</b> {estimate.travel_days} {day_word}",
            styles.duration,
        ))

    # ==============================
    # 4. HOUR BREAKDOWN (full copy only)
    # ==============================
    tasks_by_phase: dict = {phase: [] for phase in PHASE_ORDER}
    for task in sorted(estimate.tasks, key=lambda t: (t.phase, t.sort_order)):
        if task.phase in tasks_by_phase:
            tasks_by_phase[task.phase].append(task)

    if version == EstimatePdfVersion.FULL and any(tasks_by_phase.values()):
        elements.append(Paragraph("Hour Breakdown", styles.section_heading))

        for phase in PHASE_ORDER:
            phase_tasks = tasks_by_phase[phase]
            if not phase_tasks:
                continue

            elements.append(Paragraph(PHASE_LABELS[phase], styles.phase_heading))

            phase_data = [["Task", "Hours", ""]]
            for task in phase_tasks:
                tags = []
                if task.uses_heavy_equipment:
                    tags.append("Heavy equipment")
                if task.uses_redseal:
                    tags.append("Red Seal")
                phase_data.append([
                Paragraph(escape(task.description), styles.task_cell),
                f"{task.hours:g}",
                Paragraph(", ".join(tags), styles.task_cell),
            ])

            t_phase = hours_table(phase_data, [4.6 * inch, 0.8 * inch, 2.1 * inch])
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
            Paragraph("<b>Notes</b>", styles.label),
            Spacer(1, 4),
            Paragraph(rich_text(estimate.notes), styles.value),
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
            styles.footer_note,
        ),
        Paragraph(
            "Work requested beyond the Scope of Work will be treated as a change order at the "
            "listed labour rate + materials + travel.",
            styles.change_order,
        ),
        Paragraph(
            "Customer Approval: _________________________ &nbsp;&nbsp;&nbsp;Date: ____________",
            styles.signature,
        ),
        Paragraph(
            "Authorized Signature: _________________________ &nbsp;&nbsp;&nbsp;Date: ____________",
            styles.signature,
        ),
    ]))

    header_footer = partial(draw_header_footer, branding)
    doc.build(elements, onFirstPage=header_footer, onLaterPages=header_footer)

    buffer.seek(0)
    return buffer.getvalue()
