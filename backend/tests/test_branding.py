"""
Each company's documents and messages carry its own details: branding for PDFs, its
folder in S3, and its name in SMS reminders.
"""
import os

import pytest
from fastapi import HTTPException
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.models import Company  # noqa: E402
from app.services import branding, s3, sms  # noqa: E402
from app.services.branding import DEFAULT_INVOICE_TERMS, CompanyBranding  # noqa: E402
from tests.helpers import add_company, company_session  # noqa: E402


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    add_company(engine, 7, "maple", name="Maple Builders", legal_name="Maple Builders Ltd.",
                office_address="1 Oak St", phone="613-555-0100", email="billing@maple.example",
                hst_number="123RT0001", logo_s3_key="companies/7/logo.png",
                settings={"invoice_terms": "Net 30."})
    add_company(engine, 8, "bare", name="Bare Co")
    return engine


class TestBrandingForSession:
    def test_it_is_the_session_companys_details_and_logo(self, engine, monkeypatch):
        monkeypatch.setattr(branding, "download_file_from_s3", lambda key: f"bytes of {key}".encode())

        with company_session(engine, 7) as session:
            result = branding.branding_for_session(session)

        assert result == CompanyBranding(
            name="Maple Builders", legal_name="Maple Builders Ltd.", address="1 Oak St",
            phone="613-555-0100", email="billing@maple.example", hst_number="123RT0001",
            logo=b"bytes of companies/7/logo.png", invoice_terms="Net 30.",
        )

    def test_a_company_with_only_a_name(self, engine, monkeypatch):
        monkeypatch.setattr(branding, "download_file_from_s3", lambda key: None)

        with company_session(engine, 8) as session:
            result = branding.branding_for_session(session)

        assert result == CompanyBranding(name="Bare Co")
        assert result.invoice_terms == DEFAULT_INVOICE_TERMS
        assert result.contact_lines() == []


class FakeS3:
    def __init__(self):
        self.keys = []

    def put_object(self, Bucket, Key, Body, ContentType):
        self.keys.append(Key)


class TestUploads:
    def test_files_go_in_the_companys_own_folder(self, monkeypatch):
        fake = FakeS3()
        monkeypatch.setattr(s3, "get_s3_client", lambda: fake)
        monkeypatch.setattr(s3.settings, "AWS_S3_BUCKET_NAME", "bucket")

        url = s3.upload_file_to_s3(b"x", "photo.jpg", "image/jpeg", company_id=7, prefix="jobs/3")

        assert fake.keys[0].startswith("companies/7/jobs/3/")
        assert url.endswith(fake.keys[0])

    def test_without_a_bucket_uploads_are_refused_rather_than_sent_anywhere(self, monkeypatch):
        monkeypatch.setattr(s3.settings, "AWS_S3_BUCKET_NAME", "")

        with pytest.raises(HTTPException) as refused:
            s3.upload_file_to_s3(b"x", "photo.jpg", "image/jpeg", company_id=7)

        assert refused.value.status_code == 503


def test_sms_reminders_come_from_the_company(monkeypatch):
    monkeypatch.setattr(sms, "send_sms", lambda phone, body: "SM123")

    sid, body = sms.send_job_reminder(
        company_name="Maple Builders", client_name="Ann", client_phone="6135550100",
        job_title="Deck", job_address="5 Site Rd", scheduled_date="May 01, 2027",
    )

    assert body.startswith("Hi Ann, this is a reminder from Maple Builders.")
    assert "OBATEK" not in body
