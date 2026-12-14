"""
The estimate PDF's charges table and text markup: the customer copy shows only what
the client pays, the detailed copy itemizes the charges in the client's own template,
and typed scope text renders safely with **bold** support.
"""
import re
from datetime import date
from decimal import Decimal

from app.models import Client, Estimate, EstimateScaffoldingRow, EstimateTask
from app.services.branding import CompanyBranding
from app.services.work_document_pdf import rich_text
from app.services.estimate_pdf import (
    EstimatePdfVersion,
    _charges_table_rows,
    _meta_lines,
    generate_estimate_pdf,
)

BRANDING = CompanyBranding(name="Maple Builders", address="1 Oak St, Kingston, ON")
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
        rows = _charges_table_rows(_estimate(), EstimatePdfVersion.CUSTOMER)
        assert rows == [
            ["Subtotal", "$23,333.82"],
            ["HST (13%)", "$3,033.40"],
            ["Total after taxes", "$26,367.22"],
        ]

    def test_client_copy_without_hst_shows_only_the_total(self):
        rows = _charges_table_rows(_estimate(include_hst=False), EstimatePdfVersion.CUSTOMER)
        assert rows == [["Total", "$23,333.82"]]

    def test_internal_copy_still_lists_every_charge_line(self):
        rows = _charges_table_rows(_estimate(), EstimatePdfVersion.FULL)
        labels = [label for label, _ in rows]
        assert INTERNAL_LINES <= set(labels)
        assert labels[0] == "Description"
        assert rows[-2] == ["Subtotal", "$23,333.82"]
        assert rows[-1] == ["Total with HST (13%)", "$26,367.22"]
        assert ["Labour", "$18,000.00"] in rows
        assert ["Dump Fee", "/"] in rows


class TestRichText:
    def test_double_asterisks_render_bold(self):
        assert rich_text("**Tile Revision**2x techs") == "<b>Tile Revision</b>2x techs"

    def test_markup_characters_are_escaped(self):
        assert rich_text("a < b & c > d") == "a &lt; b &amp; c &gt; d"

    def test_unmatched_asterisks_are_left_as_typed(self):
        assert rich_text("2 ** 3") == "2 ** 3"

    def test_line_breaks_are_kept(self):
        assert rich_text("line one\r\nline two\nthree") == "line one<br/>line two<br/>three"


class TestGenerateEstimatePdf:
    def test_both_copies_render_scope_with_markup_characters(self):
        estimate = _estimate()
        estimate.scope_of_work = "**Bathroom** walls < 8ft & tile\nCustomer supplies vanity"
        estimate.notes = "Bring **two** ladders & a <saw>"
        for version in EstimatePdfVersion:
            assert generate_estimate_pdf(estimate, version, branding=BRANDING)[:4] == b"%PDF"


def _albert_lo_estimate():
    """The figures on the client's sample Work Estimate."""
    subtotal = Decimal("15211.00")
    hst = Decimal("1977.43")
    return Estimate(
        estimate_number="EST-2026-0101",
        scope_of_work="2x techs - remove flooring in bathroom",
        travel_days=8,
        labour_amount=Decimal("9040.00"),
        travel_amount=Decimal("1056.00"),
        materials_amount=Decimal("3350.00"),
        redseal_amount=Decimal("1560.00"),
        dump_fee=Decimal("105.00"),
        admin_amount=Decimal("100.00"),
        include_hst=True,
        subtotal=subtotal,
        hst_amount=hst,
        total=subtotal + hst,
        client=Client(
            name="Albert Lo",
            address="511 Farren Lake Lane 22A, Sharbot Lake, Ontario, Canada",
            phone_number="(416) 909-2010",
            email="albert.lo.ontario@gmail.com",
        ),
    )


class TestDetailedCopy:
    def test_rows_match_the_client_template(self):
        rows = _charges_table_rows(_albert_lo_estimate(), EstimatePdfVersion.DETAILED)
        assert rows == [
            ["Description", "Amount ($)"],
            ["Labour", "9,040.00"],
            ["Kms", "1,056.00"],
            ["Materials (before tax)", "3,350.00"],
            ["Heavy Equipment", "/"],
            ["Red Seal Trades", "1,560.00"],
            ["Rental", "/"],
            ["Fuel", "/"],
            ["Dump Fee", "105.00"],
            ["Admin Fee", "100.00"],
            ["Permit Fee", "/"],
            ["Engineering", "/"],
            ["Subtotal", "15,211.00"],
            ["Total with HST (13%)", "17,188.43"],
        ]

    def test_scaffolding_and_tooling_appear_only_when_charged(self):
        estimate = _albert_lo_estimate()
        estimate.tooling_amount = Decimal("250.00")
        estimate.scaffolding_rows = [EstimateScaffoldingRow(rate_per_day=Decimal("20.00"), quantity=2)]
        rows = _charges_table_rows(estimate, EstimatePdfVersion.DETAILED)
        assert rows[4:6] == [["Scaffolding", "320.00"], ["Tooling / Supplies", "250.00"]]

    def test_meta_has_client_email_and_no_estimate_number(self):
        estimate = _albert_lo_estimate()
        estimate.created_date = date(2026, 8, 27)
        assert _meta_lines(estimate, EstimatePdfVersion.DETAILED) == [
            "Estimate Date: August 27, 2026",
            "Client: Albert Lo",
            "Address: 511 Farren Lake Lane 22A, Sharbot Lake, Ontario, Canada",
            "Phone: (416) 909-2010",
            "Email: albert.lo.ontario@gmail.com",
        ]

    def test_other_copies_keep_the_estimate_number_and_omit_email(self):
        estimate = _albert_lo_estimate()
        for version in (EstimatePdfVersion.FULL, EstimatePdfVersion.CUSTOMER):
            lines = _meta_lines(estimate, version)
            assert lines[0] == "Estimate No: EST-2026-0101"
            assert not any(line.startswith("Email:") for line in lines)


SAMPLE_SCOPE = (
    "2x techs - pick up materials, remove flooring in bathroom, remove bathtub and enclosure walls, "
    "remove toilet and vanity, remove half tiled wall, install duct work for bathroom fan, install GFI "
    "outlet in bathroom, rough in new plumbing supply lines and drains for shower/vanity, install bathroom "
    "fan, install shower pan and wall surround including shower water fixture, install glass shower doors, "
    "install new vanity and water fixture, verify and fix sub flooring if necessary, install vinyl flooring "
    "in bathroom, install wainscoting paneling on lower half of bathroom, install 1/4 round and flooring "
    "transition pieces where applicable, fill in nail holes and caulk trim seams, paint 1/4 round trim and "
    "wainscoting, install toilet, clean up site, dump run garbage\n\n"
    "Customer to supply flooring, shower pan and surround, vanity and toilet."
)


def _page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page[^s]", pdf))


class TestPageLayout:
    def test_detailed_copy_of_the_sample_job_fits_on_one_page(self):
        estimate = _albert_lo_estimate()
        estimate.scope_of_work = SAMPLE_SCOPE
        assert _page_count(generate_estimate_pdf(estimate, EstimatePdfVersion.DETAILED, branding=BRANDING)) == 1

    def test_long_task_descriptions_render_in_the_full_copy(self):
        estimate = _albert_lo_estimate()
        estimate.tasks = [
            EstimateTask(phase=phase, description="Remove cast iron drain stack and cap " * 12,
                         hours=Decimal("7.5"), uses_heavy_equipment=True, uses_redseal=True, sort_order=order)
            for phase in ("preplanning", "build", "finishing") for order in range(6)
        ]
        assert _page_count(generate_estimate_pdf(estimate, EstimatePdfVersion.FULL, branding=BRANDING)) > 1


class TestClientDetailsMarkup:
    def test_tag_like_client_text_prints_as_typed(self):
        estimate = _albert_lo_estimate()
        estimate.client.name = "Tom's <b>Reno"
        estimate.client.address = "Lot <font>4"
        for version in EstimatePdfVersion:
            assert generate_estimate_pdf(estimate, version, branding=BRANDING)[:4] == b"%PDF"
        lines = _meta_lines(estimate, EstimatePdfVersion.DETAILED)
        assert "Client: Tom's &lt;b&gt;Reno" in lines
        assert "Address: Lot &lt;font&gt;4" in lines
