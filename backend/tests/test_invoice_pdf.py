"""
Tests for the invoice PDF (app/services/invoice_pdf.py).

Smoke coverage only - the PDF is a customer-facing artifact rendered from the invoice's
own frozen columns, so what matters here is that it still renders and that the billing
period reads correctly.
"""
import datetime as dt
from decimal import Decimal

from app.models import Client, Invoice
from app.services.branding import CompanyBranding
from app.services.invoice_pdf import _format_billing_period, generate_invoice_pdf, hst_label

BRANDING = CompanyBranding(
    name="Maple Builders",
    legal_name="Maple Builders Ltd.",
    address="1 Oak St, Kingston, ON",
    phone="613-555-0100",
    email="billing@maple.example",
    hst_number="123456789RT0001",
    invoice_terms="Net 30.",
)


class RecordingCanvas:
    """Stands in for a ReportLab canvas and keeps every string drawn on it."""

    def __init__(self):
        self.text = []

    def drawString(self, x, y, text):
        self.text.append(text)

    drawRightString = drawString

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def make_invoice(period_start=None, period_end=None):
    return Invoice(
        id=1,
        job_id=1,
        invoice_number="INV-2026-0001",
        created_date=dt.date(2026, 1, 20),
        period_start=period_start,
        period_end=period_end,
        subtotal=Decimal("640.00"),
        hst_amount=Decimal("83.20"),
        total=Decimal("723.20"),
        labour_amount=Decimal("640.00"),
    )


def make_client():
    return Client(id=1, name="Acme", phone_number="555-0100", address="1 Main St")


class TestFormatBillingPeriod:
    def test_both_bounds(self):
        invoice = make_invoice(dt.date(2026, 1, 1), dt.date(2026, 1, 15))

        assert _format_billing_period(invoice) == "January 01 - January 15, 2026"

    def test_start_only(self):
        invoice = make_invoice(period_start=dt.date(2026, 1, 1))

        assert _format_billing_period(invoice) == "From January 01, 2026"

    def test_end_only(self):
        invoice = make_invoice(period_end=dt.date(2026, 1, 15))

        assert _format_billing_period(invoice) == "Up to January 15, 2026"

    def test_no_period_renders_no_row(self):
        """A whole-job invoice reprints exactly as it was first sent to the client."""
        assert _format_billing_period(make_invoice()) is None


class TestRenders:
    def test_periodless_invoice(self):
        assert generate_invoice_pdf(make_invoice(), make_client(), BRANDING).startswith(b"%PDF")

    def test_perioded_invoice(self):
        invoice = make_invoice(dt.date(2026, 1, 1), dt.date(2026, 1, 15))

        assert generate_invoice_pdf(invoice, make_client(), BRANDING).startswith(b"%PDF")


class TestCompanyBranding:
    def drawn(self, branding):
        from app.services.invoice_pdf import draw_header_footer
        canvas = RecordingCanvas()
        draw_header_footer(branding, canvas, None)
        return canvas.text

    def test_header_and_footer_are_the_issuing_companys(self):
        text = self.drawn(BRANDING)

        assert "Maple Builders Ltd." in text
        assert "1 Oak St, Kingston, ON" in text
        assert "HST# 123456789RT0001" in text
        assert "613-555-0100  |  billing@maple.example" in text
        assert "E-transfer to billing@maple.example or cheque payable to Maple Builders Ltd." in text
        assert "Net 30." in text
        assert not any("Just Jon" in line for line in text)

    def test_details_a_company_has_not_set_are_left_out(self):
        text = self.drawn(CompanyBranding(name="Bare Co"))

        assert text[:2] == ["INVOICE", "Bare Co"]
        assert "Cheque payable to Bare Co" in text
        assert not any("HST#" in line or "None" in line for line in text)

    def test_hst_rate_is_read_from_the_invoice(self):
        assert hst_label(make_invoice(), BRANDING) == "HST (13%) - HST# 123456789RT0001"

    def test_hst_without_a_registration_number(self):
        assert hst_label(make_invoice(), CompanyBranding(name="Bare Co")) == "HST (13%)"

    def test_an_invoice_with_nothing_billed_shows_no_rate(self):
        invoice = make_invoice()
        invoice.subtotal = Decimal("0")
        invoice.hst_amount = Decimal("0")

        assert hst_label(invoice, CompanyBranding(name="Bare Co")) == "HST"

    def test_a_logo_that_is_not_an_image_falls_back_to_the_name(self):
        text = self.drawn(CompanyBranding(name="Logo Co", logo=b"not an image"))

        assert text.count("Logo Co") == 2
