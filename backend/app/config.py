"""
Application configuration using python-decouple
"""
from decouple import config
from typing import List


class Settings:
    # Database
    DATABASE_URL: str = config("DATABASE_URL", default="sqlite:///./obatek.db")
    # Migrations run as the database owner. On Postgres the app itself connects as
    # app_user, which row-level security applies to, so the two URLs differ there.
    MIGRATION_DATABASE_URL: str = config("MIGRATION_DATABASE_URL", default=DATABASE_URL)

    # JWT Settings
    SECRET_KEY: str = config("SECRET_KEY")
    ALGORITHM: str = config("ALGORITHM", default="HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = config(
        "ACCESS_TOKEN_EXPIRE_MINUTES", default=15, cast=int
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = config(
        "REFRESH_TOKEN_EXPIRE_DAYS", default=7, cast=int
    )
    # Signed out after this long with no taps or typing; the app warns IDLE_WARNING_MINUTES first.
    IDLE_TIMEOUT_MINUTES: int = config("IDLE_TIMEOUT_MINUTES", default=30, cast=int)
    IDLE_WARNING_MINUTES: int = config("IDLE_WARNING_MINUTES", default=5, cast=int)

    # Google Maps API
    GOOGLE_MAPS_API_KEY: str | None = config("GOOGLE_MAPS_API_KEY", default=None)

    # Mapbox (fallback for distance lookups when Google Maps is unavailable)
    MAPBOX_ACCESS_TOKEN: str | None = config("MAPBOX_ACCESS_TOKEN", default=None)

    # SerpApi (Home Depot pricing lookups for the estimate calculator)
    SERPAPI_KEY: str | None = config("SERPAPI_KEY", default=None)
    MATERIAL_PRICE_CACHE_TTL_HOURS: int = config(
        "MATERIAL_PRICE_CACHE_TTL_HOURS", default=168, cast=int
    )

    # CORS
    CORS_ORIGINS: List[str] = config(
        "CORS_ORIGINS",
        default="http://localhost:5173,http://localhost:3000",
        cast=lambda v: [s.strip() for s in v.split(",")],
    )

    # File uploads
    MAX_FILE_SIZE_MB: int = config("MAX_FILE_SIZE_MB", default=10, cast=int)

    # Office address for distance calculations
    OFFICE_ADDRESS: str = config(
        "OFFICE_ADDRESS",
        default="867 Brooke Valley Road, Perth, Ontario, Canada"
    )

    # Company card digits (comma-separated list of last 4 digits)
    # Receipts paid with these cards won't be reimbursed to workers
    COMPANY_CARD_DIGITS: str = config("COMPANY_CARD_DIGITS", default="5564")

    # AWS S3
    AWS_ACCESS_KEY_ID: str = config("AWS_ACCESS_KEY_ID", default="")
    AWS_SECRET_ACCESS_KEY: str = config("AWS_SECRET_ACCESS_KEY", default="")
    AWS_S3_BUCKET_NAME: str = config("AWS_S3_BUCKET_NAME", default="justjonreceipts")
    AWS_S3_REGION: str = config("AWS_S3_REGION", default="us-east-2")

    # Email (Resend)
    RESEND_API_KEY: str | None = config("RESEND_API_KEY", default=None)

    # Twilio SMS
    TWILIO_ACCOUNT_SID: str | None = config("TWILIO_ACCOUNT_SID", default=None)
    TWILIO_AUTH_TOKEN: str | None = config("TWILIO_AUTH_TOKEN", default=None)
    TWILIO_PHONE_NUMBER: str | None = config("TWILIO_PHONE_NUMBER", default=None)
    SMS_REMINDER_HOURS_BEFORE: int = config("SMS_REMINDER_HOURS_BEFORE", default=24, cast=int)

    # Frontend URL (for building password reset links)
    FRONTEND_URL: str = config("FRONTEND_URL", default="http://localhost:5173")

    # Password reset token expiry
    PASSWORD_RESET_EXPIRE_MINUTES: int = config(
        "PASSWORD_RESET_EXPIRE_MINUTES", default=15, cast=int
    )


    # Rate limits on login, sign-up, password reset and the public quick quote.
    # Turned off in the test suite, which logs in far more often than a person would.
    RATE_LIMIT_ENABLED: bool = config("RATE_LIMIT_ENABLED", default=True, cast=bool)


settings = Settings()
