"""
PDF invoice generation in the estimate's copies, in the issuing company's branding.
Uses ReportLab. Laid out like the estimates, in the "Work Estimate" template (plain
white header, simple 2-column charges table), titled Invoice, with the payment
instructions in the footer.

Companies without the invoice_templates feature get classic_invoice_pdf instead.
"""
import datetime as dt
from dataclasses import dataclass, replace
from decimal import Decimal
from enum import Enum
from functools import partial
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Table, Paragraph, Spacer

from ..models import Invoice, Client
from .branding import CompanyBranding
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

class InvoicePdfVersion(str, Enum):
    """
    FULL is for internal use: every charge line and the hours from each timesheet.
    CUSTOMER is the short invoice: subtotal, HST and total only.
    DETAILED is the itemized invoice for the client: every charge line, no hours.
    """
    FULL = "full"
    CUSTOMER = "customer"
    DETAILED = "detailed"


@dataclass(frozen=True)
class InvoiceHoursRow:
    """One timesheet's billable hours, for the internal copy."""
    date: dt.date
    worker_name: str
    hours: Decimal
    is_redseal: bool


def _line_spacing(version: InvoicePdfVersion) -> LineSpacing:
    """The estimate's spacing, with room at the bottom for the payment lines."""
    spacing = DETAILED_SPACING if version == InvoicePdfVersion.DETAILED else STANDARD_SPACING
    return replace(spacing, bottom_margin=0.9 * inch)


def _format_billing_period(invoice: Invoice) -> str | None:
    """
    The period this invoice bills, or None when it covers the whole job.

    Returning None for an unbounded period keeps every invoice issued before progress
    billing reprinting exactly as it was first sent to the client.
    """
    start, end = invoice.period_start, invoice.period_end
    if start and end:
        return f"{start.strftime('%B %d')} - {end.strftime('%B %d, %Y')}"
    if start:
        return f"From {start.strftime('%B %d, %Y')}"
    if end:
        return f"Up to {end.strftime('%B %d, %Y')}"
    return None


def _hst_label(invoice: Invoice) -> str:
    """The rate is read back from the invoice's own figures, so a reprint shows what was charged."""
    if not invoice.subtotal:
        return "HST"
    rate = (Decimal(invoice.hst_amount) / Decimal(invoice.subtotal) * 100).quantize(Decimal("0.1"))
    return f"HST ({rate.normalize():f}%)"


def _when_charged(label: str, amount) -> list[tuple]:
    """A line the client's template doesn't have, listed only when it carries an amount."""
    return [(label, amount)] if amount and amount > 0 else []


def _full_charge_lines(invoice: Invoice) -> list[tuple]:
    kms_label = "Kms"
    if invoice.travel_amount:
        kms_label = f"Kms ({invoice.total_distance_km:,.0f} km @ ${invoice.km_rate:,.2f}/km)"
    return [
        ("Labour", invoice.labour_amount - invoice.redseal_amount),
        (kms_label, invoice.travel_amount),
        ("Materials (before tax)", invoice.materials_amount),
        *_when_charged("Inventory Materials Used", invoice.inventory_materials),
        ("Scaffolding", invoice.scaffolding_amount),
        ("Tooling / Supplies", invoice.tooling_amount),
        ("Heavy Equipment", invoice.heavy_equipment_amount),
        ("Red Seal Labour", invoice.redseal_amount),
        ("Rental", invoice.rental_amount),
        ("Fuel", invoice.fuel_amount),
        ("Dump Fee", invoice.dump_fee),
        ("Admin Fee", invoice.admin_fee),
        ("Permit Fee", invoice.permits_fee),
        ("Engineering Fee", invoice.engineering_fee),
    ]


def _detailed_charge_lines(invoice: Invoice) -> list[tuple]:
    """The charge lines of the client's own Work Estimate template, as on the detailed estimate."""
    return [
        ("Labour", invoice.labour_amount - invoice.redseal_amount),
        ("Kms", invoice.travel_amount),
        ("Materials (before tax)", invoice.materials_amount),
        *_when_charged("Inventory Materials Used", invoice.inventory_materials),
        *_when_charged("Scaffolding", invoice.scaffolding_amount),
        *_when_charged("Tooling / Supplies", invoice.tooling_amount),
        ("Heavy Equipment", invoice.heavy_equipment_amount),
        ("Red Seal Trades", invoice.redseal_amount),
        ("Rental", invoice.rental_amount),
        ("Fuel", invoice.fuel_amount),
        ("Dump Fee", invoice.dump_fee),
        ("Admin Fee", invoice.admin_fee),
        ("Permit Fee", invoice.permits_fee),
        ("Engineering", invoice.engineering_fee),
    ]


def _totals_rows(invoice: Invoice, currency_sign: str) -> list[list[str]]:
    rows = [["Subtotal", f"{currency_sign}{invoice.subtotal:,.2f}"]]
    if invoice.hst_amount:
        rows.append([_hst_label(invoice), f"{currency_sign}{invoice.hst_amount:,.2f}"])
    rows.append(["Total Due", f"{currency_sign}{invoice.total:,.2f}"])
    return rows


def _charges_table_rows(invoice: Invoice, version: InvoicePdfVersion) -> list[list[str]]:
    """
    The rows of the charges table.

    The customer copy shows only what the client pays, never how the price is built up.
    The full and detailed copies list every charge line, with '/' for the unused ones.
    """
    if version == InvoicePdfVersion.CUSTOMER:
        if not invoice.hst_amount:
            return [["Total Due", f"${invoice.total:,.2f}"]]
        return _totals_rows(invoice, "$")

    if version == InvoicePdfVersion.DETAILED:
        charge_lines, currency_sign = _detailed_charge_lines(invoice), ""
    else:
        charge_lines, currency_sign = _full_charge_lines(invoice), "$"
    rows = [["Description", "Amount ($)"]]
    rows.extend([label, amount_or_slash(amount, currency_sign)] for label, amount in charge_lines)
    rows.extend(_totals_rows(invoice, currency_sign))
    return rows


def _charges_table(invoice: Invoice, version: InvoicePdfVersion) -> Table:
    if version == InvoicePdfVersion.DETAILED:
        column_widths = [4.6 * inch, 1.3 * inch]
    else:
        column_widths = [5.0 * inch, 2.0 * inch]
    return charges_table(
        _charges_table_rows(invoice, version),
        totals_only=version == InvoicePdfVersion.CUSTOMER,
        row_padding=_line_spacing(version).charges_row_padding,
        column_widths=column_widths,
        total_rows=len(_totals_rows(invoice, "")),
    )


def _meta_lines(invoice: Invoice, client: Client, version: InvoicePdfVersion) -> list[str]:
    """The invoice and client details under the title. The detailed copy adds the client's email."""
    lines = [
        f"Invoice No: {escape(invoice.invoice_number)}",
        f"Invoice Date: {invoice.created_date.strftime('%B %d, %Y')}",
    ]
    if invoice.due_date:
        lines.append(f"Due Date: {invoice.due_date.strftime('%B %d, %Y')}")
    billing_period = _format_billing_period(invoice)
    if billing_period:
        lines.append(f"Billing Period: {billing_period}")
    lines.append(f"Bill To: {escape(client.name)}")
    if client.address:
        lines.append(f"Address: {escape(client.address.replace(chr(10), ', '))}")
    if client.phone_number:
        lines.append(f"Phone: {escape(client.phone_number)}")
    if client.email and version == InvoicePdfVersion.DETAILED:
        lines.append(f"Email: {escape(client.email)}")
    return lines


def _hours_section(hours: list[InvoiceHoursRow], styles) -> list:
    rows = [["Date", "Worker", "Hours", ""]]
    for row in hours:
        rows.append([
            row.date.strftime("%b %d, %Y"),
            Paragraph(escape(row.worker_name), styles.task_cell),
            f"{row.hours:g}",
            "Red Seal" if row.is_redseal else "",
        ])
    total_hours = sum((row.hours for row in hours), Decimal("0"))
    rows.append(["", "Total", f"{total_hours:g}", ""])
    table = hours_table(rows, [1.3 * inch, 3.6 * inch, 0.8 * inch, 1.8 * inch])
    return [Paragraph("Hours", styles.section_heading), table, Spacer(1, 0.2 * inch)]


def generate_invoice_pdf(
    invoice: Invoice,
    client: Client,
    version: InvoicePdfVersion = InvoicePdfVersion.FULL,
    *,
    branding: CompanyBranding,
    hours: list[InvoiceHoursRow] = (),
) -> bytes:
    """
    Generate a PDF invoice and return it as bytes. See InvoicePdfVersion for what each copy
    shows; hours is the per-timesheet breakdown the full copy prints.
    """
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
    styles = document_styles(spacing)

    elements = [
        Paragraph("Invoice", styles.title),
        Paragraph("<br/>".join(_meta_lines(invoice, client, version)), styles.meta),
        Spacer(1, spacing.after_meta),
    ]

    if invoice.scope_of_work:
        elements.append(Paragraph("Scope of Work", styles.section_heading))
        elements.append(Paragraph(rich_text(invoice.scope_of_work), styles.scope))

    if version == InvoicePdfVersion.FULL and hours:
        elements.extend(_hours_section(hours, styles))

    elements.append(KeepTogether([_charges_table(invoice, version)]))
    elements.append(Spacer(1, spacing.after_charges))

    if invoice.notes:
        elements.append(KeepTogether([
            Paragraph("<b>Notes</b>", styles.label),
            Spacer(1, 4),
            Paragraph(rich_text(invoice.notes), styles.value),
        ]))

    payment_lines = (branding.payment_instructions, branding.invoice_terms)
    header_footer = partial(draw_header_footer, branding, footer_lines=payment_lines)
    doc.build(elements, onFirstPage=header_footer, onLaterPages=header_footer)

    buffer.seek(0)
    return buffer.getvalue()
