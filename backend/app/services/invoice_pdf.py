"""
PDF invoice generation, in the issuing company's branding
Uses ReportLab to generate professional invoices
"""
from decimal import Decimal
from functools import partial
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_RIGHT

from ..models import Invoice, Client
from .branding import CompanyBranding, draw_logo

# Theme
THEME_COLOR = colors.HexColor("#1a1a2e")
ACCENT_COLOR = colors.HexColor("#2c5f78")
TEXT_COLOR = colors.HexColor("#333333")
LIGHT_BG = colors.HexColor("#f8f9fa")
BORDER_COLOR = colors.HexColor("#dee2e6")


def draw_header_footer(branding: CompanyBranding, canvas, doc):
    """Draw static header and footer on every page."""
    canvas.saveState()
    page_width, page_height = letter

    # --- HEADER ---
    header_height = 1.4 * inch
    canvas.setFillColor(THEME_COLOR)
    canvas.rect(0, page_height - header_height, page_width, header_height, fill=1, stroke=0)

    # Left side: Company info
    canvas.setFillColor(colors.white)
    left_x = 0.5 * inch
    top_y = page_height - 0.35 * inch

    canvas.setFont("Helvetica-Bold", 24)
    canvas.drawString(left_x, top_y, "INVOICE")

    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(left_x, top_y - 24, branding.document_name)

    canvas.setFont("Helvetica", 9)
    for i, line in enumerate(branding.contact_lines(phone_and_email_together=True)):
        canvas.drawString(left_x, top_y - 38 - 12 * i, line)

    # Right side: Logo or text fallback
    right_x = page_width - 0.5 * inch
    drew_logo = draw_logo(
        canvas, branding,
        right_x - 1.8 * inch, page_height - header_height + 0.2 * inch,
        1.8 * inch, 1.0 * inch, anchor="sw",
    )
    if not drew_logo:
        _draw_logo_text(canvas, branding, right_x, top_y)

    # --- FOOTER ---
    footer_top = 0.85 * inch
    canvas.setStrokeColor(BORDER_COLOR)
    canvas.setLineWidth(0.5)
    canvas.line(0.5 * inch, footer_top, page_width - 0.5 * inch, footer_top)

    canvas.setFillColor(TEXT_COLOR)
    canvas.setFont("Helvetica", 8)
    y = footer_top - 14
    canvas.drawString(0.5 * inch, y, branding.payment_instructions)
    canvas.drawString(0.5 * inch, y - 12, branding.invoice_terms)

    # Powered by OBATEK (bottom right)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#999999"))
    canvas.drawRightString(right_x, 0.3 * inch, "Powered by OBATEK")

    canvas.restoreState()


def _draw_logo_text(canvas, branding: CompanyBranding, right_x, top_y):
    """Fallback: draw company name as styled text instead of logo image."""
    canvas.setFont("Helvetica-Bold", 14)
    canvas.setFillColor(colors.white)
    canvas.drawRightString(right_x, top_y - 10, branding.name)


def hst_label(invoice: Invoice, branding: CompanyBranding) -> str:
    """
    "HST (13%) - HST# ...". The rate is read back from the invoice's own figures, so a
    reprint shows what was charged even if the company's rate has changed since.
    """
    parts = ["HST"]
    if invoice.subtotal:
        rate = (Decimal(invoice.hst_amount) / Decimal(invoice.subtotal) * 100).quantize(Decimal("0.1"))
        parts.append(f"({rate.normalize():f}%)")
    label = " ".join(parts)
    return f"{label} - {branding.hst_line}" if branding.hst_line else label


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


def generate_invoice_pdf(invoice: Invoice, client: Client, branding: CompanyBranding) -> bytes:
    """Generate a PDF invoice and return it as bytes."""
    buffer = BytesIO()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        topMargin=1.7 * inch,
        bottomMargin=1.1 * inch,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
    )

    elements = []
    styles = getSampleStyleSheet()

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
    bill_to_header = ParagraphStyle(
        "BillToHeader", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=9,
        alignment=TA_RIGHT, textColor=TEXT_COLOR,
    )
    bill_to_text = ParagraphStyle(
        "BillToText", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9,
        alignment=TA_RIGHT, textColor=TEXT_COLOR, leading=13,
    )
    section_heading = ParagraphStyle(
        "SectionHeading", parent=styles["Normal"],
        fontName="Helvetica-Bold", fontSize=11,
        textColor=THEME_COLOR, spaceAfter=6, spaceBefore=12,
    )
    scope_style = ParagraphStyle(
        "ScopeText", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9,
        textColor=TEXT_COLOR, leading=14, spaceAfter=12,
    )

    # ==============================
    # 1. INVOICE META & BILL TO
    # ==============================
    inv_data = [
        [Paragraph("Invoice No.", label_style), Paragraph(str(invoice.invoice_number), value_style)],
        [Paragraph("Date", label_style), Paragraph(invoice.created_date.strftime("%B %d, %Y"), value_style)],
    ]

    billing_period = _format_billing_period(invoice)
    if billing_period:
        inv_data.append(
            [Paragraph("Billing Period", label_style), Paragraph(billing_period, value_style)]
        )

    t_left = Table(inv_data, colWidths=[1.0 * inch, 2.2 * inch])
    t_left.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    address_parts = [client.name]
    if client.address:
        address_parts.extend(client.address.split("\n"))

    bill_to_flowables = [Paragraph("<b>Bill To</b>", bill_to_header)]
    for part in address_parts:
        bill_to_flowables.append(Paragraph(part, bill_to_text))

    top_table_data = [[t_left, bill_to_flowables]]
    t_top = Table(top_table_data, colWidths=[3.75 * inch, 3.75 * inch])
    t_top.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
    ]))

    elements.append(t_top)
    elements.append(Spacer(1, 0.3 * inch))

    # ==============================
    # 2. SCOPE OF WORK
    # ==============================
    if invoice.scope_of_work:
        elements.append(Paragraph("SCOPE OF WORK", section_heading))
        elements.append(Paragraph(invoice.scope_of_work, scope_style))
        elements.append(Spacer(1, 0.1 * inch))

    # ==============================
    # 3. CHARGES SUMMARY TABLE
    # ==============================
    elements.append(Paragraph("CHARGES SUMMARY", section_heading))

    charges_header = ["Description", "Detail", "Amount"]
    charges_data = [charges_header]

    charges_data.append(["Labour", "", f"${invoice.labour_amount:,.2f}"])

    km_display = f"{invoice.total_distance_km:,.0f} km @ ${invoice.km_rate:,.2f}/km"
    charges_data.append(["Travel", km_display, f"${invoice.travel_amount:,.2f}"])

    charges_data.append(["Materials (before tax)", "", f"${invoice.materials_amount:,.2f}"])

    if invoice.inventory_materials > 0:
        charges_data.append(["Inventory Materials Used", "", f"${invoice.inventory_materials:,.2f}"])

    if invoice.dump_fee > 0:
        charges_data.append(["Dump Fee", "", f"${invoice.dump_fee:,.2f}"])

    if invoice.admin_fee > 0:
        charges_data.append(["Admin Fee", "", f"${invoice.admin_fee:,.2f}"])

    col_widths = [2.8 * inch, 2.4 * inch, 2.3 * inch]
    t_charges = Table(charges_data, colWidths=col_widths)

    charges_style = [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
        ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BG),
        ("LINEBELOW", (0, 0), (-1, 0), 1, BORDER_COLOR),
        ("LINEBELOW", (0, -1), (-1, -1), 1, BORDER_COLOR),
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (0, -1), 6),
    ]

    for i in range(1, len(charges_data)):
        if i % 2 == 0:
            charges_style.append(("BACKGROUND", (0, i), (-1, i), LIGHT_BG))

    t_charges.setStyle(TableStyle(charges_style))
    elements.append(t_charges)
    elements.append(Spacer(1, 0.2 * inch))

    # ==============================
    # 4. TOTALS
    # ==============================
    totals_data = [
        ["Subtotal", f"${invoice.subtotal:,.2f}"],
        [hst_label(invoice, branding), f"${invoice.hst_amount:,.2f}"],
        ["Total Due", f"${invoice.total:,.2f}"],
    ]

    t_totals = Table(totals_data, colWidths=[2.5 * inch, 1.5 * inch])
    t_totals.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_COLOR),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LINEABOVE", (0, -1), (-1, -1), 1.5, THEME_COLOR),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, -1), (-1, -1), 12),
        ("TEXTCOLOR", (0, -1), (-1, -1), THEME_COLOR),
        ("TOPPADDING", (0, -1), (-1, -1), 10),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 10),
    ]))

    totals_wrapper = Table([[None, t_totals]], colWidths=[3.5 * inch, 4.0 * inch])
    elements.append(totals_wrapper)
    elements.append(Spacer(1, 0.3 * inch))

    # ==============================
    # 5. NOTES
    # ==============================
    if invoice.notes:
        elements.append(Paragraph("<b>Notes</b>", label_style))
        elements.append(Spacer(1, 4))
        elements.append(Paragraph(invoice.notes, value_style))

    header_footer = partial(draw_header_footer, branding)
    doc.build(elements, onFirstPage=header_footer, onLaterPages=header_footer)

    buffer.seek(0)
    return buffer.getvalue()
