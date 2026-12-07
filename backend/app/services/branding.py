"""
What a company's documents and messages say about it: name, contact details, HST
number, logo and payment terms. PDFs, SMS and email read these instead of any
hard-coded business.
"""
from dataclasses import dataclass
from io import BytesIO

from reportlab.lib.utils import ImageReader
from sqlmodel import Session

from ..models import Company
from ..tenancy import CompanyScopeError, session_company_id
from .s3 import download_file_from_s3

INVOICE_TERMS_SETTING = "invoice_terms"
DEFAULT_INVOICE_TERMS = "Total payable upon receipt."


@dataclass(frozen=True)
class CompanyBranding:
    name: str
    legal_name: str | None = None
    address: str | None = None
    phone: str | None = None
    email: str | None = None
    hst_number: str | None = None
    logo: bytes | None = None
    invoice_terms: str = DEFAULT_INVOICE_TERMS

    @classmethod
    def for_company(cls, company: Company, logo: bytes | None = None) -> "CompanyBranding":
        return cls(
            name=company.name,
            legal_name=company.legal_name,
            address=company.office_address,
            phone=company.phone,
            email=company.email,
            hst_number=company.hst_number,
            logo=logo,
            invoice_terms=(company.settings or {}).get(INVOICE_TERMS_SETTING, DEFAULT_INVOICE_TERMS),
        )

    @property
    def document_name(self) -> str:
        """The name printed on documents: the legal name when there is one."""
        return self.legal_name or self.name

    @property
    def hst_line(self) -> str | None:
        return f"HST# {self.hst_number}" if self.hst_number else None

    @property
    def payment_instructions(self) -> str:
        if self.email:
            return f"E-transfer to {self.email} or cheque payable to {self.document_name}"
        return f"Cheque payable to {self.document_name}"

    def contact_lines(self, phone_and_email_together: bool = False) -> list[str]:
        """Address, HST number, phone and email, leaving out whatever the company hasn't set."""
        lines = [self.address, self.hst_line]
        if phone_and_email_together:
            lines.append("  |  ".join(part for part in (self.phone, self.email) if part) or None)
        else:
            lines += [self.phone, self.email]
        return [line for line in lines if line]

    def logo_image(self) -> ImageReader | None:
        if not self.logo:
            return None
        try:
            return ImageReader(BytesIO(self.logo))
        except Exception:
            return None


def branding_for_session(session: Session) -> CompanyBranding:
    """The branding of the company this session is scoped to, with its logo from S3."""
    company_id = session_company_id(session)
    if company_id is None:
        raise CompanyScopeError("Branding requested from a session with no company")
    company = session.get(Company, company_id)
    return CompanyBranding.for_company(company, download_file_from_s3(company.logo_s3_key))


def draw_logo(canvas, branding: CompanyBranding, x: float, y: float, width: float, height: float, anchor: str) -> bool:
    """Draws the company logo if it has one that reads as an image. Returns whether it did."""
    image = branding.logo_image()
    if image is None:
        return False
    try:
        canvas.drawImage(image, x, y, width=width, height=height, preserveAspectRatio=True, anchor=anchor, mask="auto")
    except Exception:
        return False
    return True
