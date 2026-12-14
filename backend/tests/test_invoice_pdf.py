"""
Tests for the invoice PDFs: the classic layout (app/services/classic_invoice_pdf.py) and
the estimate-style Full, Customer and Detailed copies (app/services/invoice_pdf.py).

Mostly smoke coverage - the PDF is a customer-facing artifact rendered from the invoice's
own frozen columns, so what matters here is that it still renders, that the billing
period reads correctly, and which lines each copy shows.
"""
import datetime as dt
from decimal import Decimal

from app.models import Client, Invoice
from app.services.branding import CompanyBranding
from app.services.classic_invoice_pdf import generate_classic_invoice_pdf, hst_label
from app.services.invoice_pdf import (
    InvoiceHoursRow,
    InvoicePdfVersion,
    _charges_table_rows,
    _format_billing_period,
    _meta_lines,
    generate_invoice_pdf,
)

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
        assert generate_classic_invoice_pdf(make_invoice(), make_client(), BRANDING).startswith(b"%PDF")

    def test_perioded_invoice(self):
        invoice = make_invoice(dt.date(2026, 1, 1), dt.date(2026, 1, 15))

        assert generate_classic_invoice_pdf(invoice, make_client(), BRANDING).startswith(b"%PDF")


class TestCompanyBranding:
    def drawn(self, branding):
        from app.services.classic_invoice_pdf import draw_header_footer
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


def make_itemized_invoice(**overrides):
    fields = dict(
        id=2,
        job_id=1,
        invoice_number="INV-2026-0002",
        created_date=dt.date(2026, 2, 28),
        due_date=dt.date(2026, 3, 30),
        labour_amount=Decimal("1440.00"),
        redseal_amount=Decimal("800.00"),
        travel_amount=Decimal("150.00"),
        total_distance_km=Decimal("100.00"),
        km_rate=Decimal("1.50"),
        materials_amount=Decimal("40.00"),
        scaffolding_amount=Decimal("500.00"),
        rental_amount=Decimal("200.00"),
        subtotal=Decimal("2330.00"),
        hst_amount=Decimal("302.90"),
        total=Decimal("2632.90"),
        scope_of_work="**Deck** rebuild <front & back>",
        notes="Thanks & see you soon",
    )
    fields.update(overrides)
    return Invoice(**fields)


SAMPLE_HOURS = [
    InvoiceHoursRow(date=dt.date(2026, 2, 10), worker_name="Sam <lead>", hours=Decimal("8"), is_redseal=True),
    InvoiceHoursRow(date=dt.date(2026, 2, 11), worker_name="Alex", hours=Decimal("6.5"), is_redseal=False),
]


class TestChargesTableRows:
    def test_customer_copy_shows_only_subtotal_hst_and_total(self):
        rows = _charges_table_rows(make_itemized_invoice(), InvoicePdfVersion.CUSTOMER)

        assert rows == [
            ["Subtotal", "$2,330.00"],
            ["HST (13%)", "$302.90"],
            ["Total Due", "$2,632.90"],
        ]

    def test_customer_copy_without_hst_shows_only_the_total(self):
        invoice = make_itemized_invoice(hst_amount=Decimal("0"), total=Decimal("2330.00"))

        assert _charges_table_rows(invoice, InvoicePdfVersion.CUSTOMER) == [["Total Due", "$2,330.00"]]

    def test_full_copy_splits_labour_and_red_seal_and_lists_every_line(self):
        rows = _charges_table_rows(make_itemized_invoice(), InvoicePdfVersion.FULL)

        assert rows[0] == ["Description", "Amount ($)"]
        assert ["Labour", "$640.00"] in rows
        assert ["Red Seal Labour", "$800.00"] in rows
        assert ["Kms (100 km @ $1.50/km)", "$150.00"] in rows
        assert ["Scaffolding", "$500.00"] in rows
        assert ["Tooling / Supplies", "/"] in rows
        assert ["Engineering Fee", "/"] in rows
        assert rows[-3:] == [["Subtotal", "$2,330.00"], ["HST (13%)", "$302.90"], ["Total Due", "$2,632.90"]]

    def test_itemized_lines_add_up_to_the_subtotal(self):
        for version in (InvoicePdfVersion.FULL, InvoicePdfVersion.DETAILED):
            rows = _charges_table_rows(make_itemized_invoice(), version)
            charged = [amount for _, amount in rows[1:-3] if amount != "/"]
            total = sum(Decimal(amount.replace("$", "").replace(",", "")) for amount in charged)
            assert total == Decimal("2330.00"), version

    def test_detailed_copy_follows_the_client_template(self):
        rows = _charges_table_rows(make_itemized_invoice(), InvoicePdfVersion.DETAILED)
        labels = [label for label, _ in rows]

        assert ["Labour", "640.00"] in rows
        assert ["Red Seal Trades", "800.00"] in rows
        assert "Engineering" in labels
        assert "Scaffolding" in labels
        assert "Tooling / Supplies" not in labels
        assert "Inventory Materials Used" not in labels

    def test_inventory_materials_appear_when_used(self):
        invoice = make_itemized_invoice(inventory_materials=Decimal("30.00"))

        for version in (InvoicePdfVersion.FULL, InvoicePdfVersion.DETAILED):
            labels = [label for label, _ in _charges_table_rows(invoice, version)]
            assert "Inventory Materials Used" in labels


class TestMetaLines:
    def test_every_copy_keeps_the_invoice_number_and_dates(self):
        for version in InvoicePdfVersion:
            lines = _meta_lines(make_itemized_invoice(), make_client(), version)
            assert "Invoice No: INV-2026-0002" in lines
            assert "Due Date: March 30, 2026" in lines

    def test_only_the_detailed_copy_adds_the_email(self):
        client = make_client()
        client.email = "acme@example.com"

        assert "Email: acme@example.com" in _meta_lines(make_itemized_invoice(), client, InvoicePdfVersion.DETAILED)
        assert "Email: acme@example.com" not in _meta_lines(make_itemized_invoice(), client, InvoicePdfVersion.FULL)

    def test_client_text_is_escaped(self):
        client = Client(id=1, name="Smith & Sons <Ltd>", phone_number="555", address="1 <Main>")

        lines = _meta_lines(make_itemized_invoice(), client, InvoicePdfVersion.FULL)

        assert "Bill To: Smith &amp; Sons &lt;Ltd&gt;" in lines


class TestEveryCopyRenders:
    def test_each_version_renders_with_markup_characters(self):
        for version in InvoicePdfVersion:
            pdf = generate_invoice_pdf(make_itemized_invoice(), make_client(), version, branding=BRANDING, hours=SAMPLE_HOURS)
            assert pdf.startswith(b"%PDF"), version

    def test_full_copy_lists_the_hours(self):
        from app.services.invoice_pdf import _hours_section
        from app.services.work_document_pdf import STANDARD_SPACING, document_styles

        heading, table, _ = _hours_section(SAMPLE_HOURS, document_styles(STANDARD_SPACING))

        assert heading.text == "Hours"
        assert table._cellvalues[1][0] == "Feb 10, 2026"
        assert table._cellvalues[1][3] == "Red Seal"
        assert table._cellvalues[-1] == ["", "Total", "14.5", ""]


class TestEstimateStyleBranding:
    def test_header_and_payment_lines_are_the_issuing_companys(self):
        from app.services.work_document_pdf import draw_header_footer

        canvas = RecordingCanvas()
        draw_header_footer(BRANDING, canvas, None, footer_lines=(BRANDING.payment_instructions, BRANDING.invoice_terms))

        assert "Maple Builders Ltd." in canvas.text
        assert "E-transfer to billing@maple.example or cheque payable to Maple Builders Ltd." in canvas.text
        assert "Net 30." in canvas.text
        assert not any("Just Jon" in line for line in canvas.text)
