from pydantic import BaseModel
from datetime import date
import os

if "JWT_SECRET_KEY" not in os.environ:
    from dotenv import load_dotenv

    load_dotenv("../.env")


# 'authjwt_secret_key' stores the secret key for encoding and decoding
class Settings(BaseModel):
    authjwt_secret_key: str = os.getenv("JWT_SECRET_KEY")
    authjwt_token_location: set = {"headers"}
    # Allow JWT cookies to be sent over https only
    authjwt_cookie_secure: bool = False
    # Enable csrf double submit protection.
    authjwt_cookie_csrf_protect: bool = False
    # makes your website more secure from CSRF Attacks
    authjwt_cookie_samesite: str = "lax"
    # DB service base URL
    db_url: str = os.environ.get("DB_SERVICE_URL")
    TOKEN: str = os.environ.get("DB_SERVICE_TOKEN")
    SQS_ACCESS_KEY: str = os.environ.get("SQS_ACCESS_KEY")
    SQS_SECRET_ACCESS_KEY: str = os.environ.get("SQS_SECRET_ACCESS_KEY")
    AWS_SQS_URL: str = os.environ.get("AWS_SQS_URL")
    OTP_SERVICE_URL: str = os.environ.get("OTP_SERVICE_URL", "")
    SASHAKT_API_URL: str = os.environ.get("SASHAKT_API_URL", "")
    SASHAKT_WEBAPP_URL: str = os.environ.get("SASHAKT_WEBAPP_URL", "")
    SASHAKT_ADMIN_EMAIL: str = os.environ.get("SASHAKT_ADMIN_EMAIL", "")
    SASHAKT_ADMIN_PASSWORD: str = os.environ.get("SASHAKT_ADMIN_PASSWORD", "")
    # Partner login (see services/partner_service.py): a JSON list of partners,
    # each with the SHA-256 of its API key. Empty means partner login is off.
    PARTNER_KEYS: str = os.environ.get("PARTNER_KEYS", "[]")
    # Base URL of the portal frontend; partner login links point at its /partner page.
    PORTAL_FRONTEND_URL: str = os.environ.get("PORTAL_FRONTEND_URL", "")

    # Business logic configuration
    DEFAULT_ACADEMIC_YEAR: str = os.environ.get("DEFAULT_ACADEMIC_YEAR", "2025-2026")


# JWT settings
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")


settings = Settings()


def get_current_academic_year(reference_date: date = None) -> str:
    """Return the current academic year using April as the rollover month."""
    current_date = reference_date or date.today()
    ay_start_year = (
        current_date.year if current_date.month >= 4 else current_date.year - 1
    )
    return f"{ay_start_year}-{ay_start_year + 1}"
