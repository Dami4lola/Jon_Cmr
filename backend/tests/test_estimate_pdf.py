"""
The estimate PDF's charges table and text markup: the client copy shows only what
the client pays, and typed scope text renders safely with **bold** support.
"""
from decimal import Decimal

from app.models import Estimate
from app.services.estimate_pdf import _charges_table_rows, _rich_text, generate_estimate_pdf

INTERNAL_LINES = {"Labour", "Kms", "Materials (before tax)", "Admin Fee", "Scaffolding", "Dump Fee"}


def _estimate(include_hst=True):
    subtotal = Decimal("23333.82")
    hst = Decimal("3033.40") if include_hst else Decimal("0")
    return Estimate(
        estimate_number="EST-2026-0093",
        scope_of_work="**Tile Revision**2x techs - remove flooring",
        travel_days=17,
        labour_amount=Decimal("18000.00"),
        travel_amount=Decimal("1200.00"),
        materials_amount=Decimal("3000.00"),
        admin_amount=Decimal("1133.82"),
        include_hst=include_hst,
        subtotal=subtotal,
        hst_amount=hst,
        total=subtotal + hst,
    )


class TestChargesTableRows:
    def test_client_copy_shows_only_subtotal_hst_and_total(self):
        rows = _charges_table_rows(_estimate(), customer_copy=True)
        assert rows == [
            ["Subtotal", "$23,333.82"],
            ["HST (13%)", "$3,033.40"],
            ["Total after taxes", "$26,367.22"],
        ]

    def test_client_copy_without_hst_shows_only_the_total(self):
        rows = _charges_table_rows(_estimate(include_hst=False), customer_copy=True)
        assert rows == [["Total", "$23,333.82"]]

    def test_internal_copy_still_lists_every_charge_line(self):
        rows = _charges_table_rows(_estimate(), customer_copy=False)
        labels = [label for label, _ in rows]
        assert INTERNAL_LINES <= set(labels)
        assert labels[0] == "Description"
        assert rows[-2] == ["Subtotal", "$23,333.82"]
        assert rows[-1] == ["Total with HST (13%)", "$26,367.22"]
        assert ["Labour", "$18,000.00"] in rows
        assert ["Dump Fee", "/"] in rows


class TestRichText:
    def test_double_asterisks_render_bold(self):
        assert _rich_text("**Tile Revision**2x techs") == "<b>Tile Revision</b>2x techs"

    def test_markup_characters_are_escaped(self):
        assert _rich_text("a < b & c > d") == "a &lt; b &amp; c &gt; d"

    def test_unmatched_asterisks_are_left_as_typed(self):
        assert _rich_text("2 ** 3") == "2 ** 3"

    def test_line_breaks_are_kept(self):
        assert _rich_text("line one\r\nline two\nthree") == "line one<br/>line two<br/>three"


class TestGenerateEstimatePdf:
    def test_both_copies_render_scope_with_markup_characters(self):
        estimate = _estimate()
        estimate.scope_of_work = "**Bathroom** walls < 8ft & tile\nCustomer supplies vanity"
        estimate.notes = "Bring **two** ladders & a <saw>"
        for customer_copy in (True, False):
            assert generate_estimate_pdf(estimate, customer_copy=customer_copy)[:4] == b"%PDF"
