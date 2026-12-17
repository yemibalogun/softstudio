"""
Environment-specific application configuration.

All secrets/config come from environment variables. Never hard-code
credentials here. See .env.example for the full list of variables.
"""
import os
from datetime import timedelta

basedir = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))


def _bool_env(key: str, default: bool = False) -> bool:
    val = os.environ.get(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _db_url(key: str, default: str) -> str:
    """
    The database URL with the driver we actually ship named explicitly.

    A bare "postgresql://" URL leaves the driver up to SQLAlchemy's
    default, and that default changed: 2.0 picks psycopg2, 2.1 picks
    psycopg 3. requirements.txt ships psycopg2-binary, so an unpinned
    install of 2.1 would import a driver that is not there. Naming the
    driver keeps the URL meaning the same thing across versions, whatever
    DATABASE_URL a deployment sets. "postgres://" is also normalised,
    since SQLAlchemy dropped that alias.
    """
    url = os.environ.get(key, default)
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


class BaseConfig:
    """Shared configuration across all environments."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-in-production")

    SQLALCHEMY_DATABASE_URI = _db_url(
        "DATABASE_URL", "postgresql://softstudio:softstudio@db:5432/softstudio"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Site identity
    SITE_NAME = os.environ.get("SITE_NAME", "Jaybalo Studio")
    SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")

    # Sessions / cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False  # overridden to True in ProductionConfig
    PERMANENT_SESSION_LIFETIME = timedelta(days=14)
    REMEMBER_COOKIE_DURATION = timedelta(days=30)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"

    # CSRF (Flask-WTF)
    WTF_CSRF_TIME_LIMIT = None
    WTF_CSRF_SSL_STRICT = False  # overridden to True in ProductionConfig

    # OAuth
    GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID")
    GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET")
    GITHUB_CLIENT_ID = os.environ.get("GITHUB_CLIENT_ID")
    GITHUB_CLIENT_SECRET = os.environ.get("GITHUB_CLIENT_SECRET")

    # Mail
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = _bool_env("MAIL_USE_TLS", True)
    MAIL_USE_SSL = _bool_env("MAIL_USE_SSL", False)
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "no-reply@example.com")

    # Payments (provider-agnostic; see app/payments/services.py)
    PAYMENT_PROVIDER = os.environ.get("PAYMENT_PROVIDER", "flutterwave")
    PAYMENT_SECRET_KEY = os.environ.get("PAYMENT_SECRET_KEY")
    PAYMENT_PUBLIC_KEY = os.environ.get("PAYMENT_PUBLIC_KEY")
    PAYMENT_WEBHOOK_SECRET = os.environ.get("PAYMENT_WEBHOOK_SECRET")
    DEFAULT_CURRENCY = os.environ.get("DEFAULT_CURRENCY", "NGN")
    # Naija Current Affairs Pass (app/naija_quiz/routes.py). Separate from the
    # keys above so the game can take payments while courses do not.
    NAIJA_QUIZ_FLW_PUBLIC_KEY = os.environ.get("NAIJA_QUIZ_FLW_PUBLIC_KEY")
    NAIJA_QUIZ_FLW_SECRET_KEY = os.environ.get("NAIJA_QUIZ_FLW_SECRET_KEY")

    # Uploads
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB, whole request (Flask returns 413 above this)
    # Public images written by app/uploads.py, served at /static/images/uploads/.
    # In Docker this directory is a named volume shared with nginx.
    UPLOAD_FOLDER = os.environ.get(
        "UPLOAD_FOLDER", os.path.join(basedir, "app", "static", "images", "uploads")
    )
    IMAGE_UPLOAD_MAX_BYTES = 5 * 1024 * 1024  # 5 MB per image
    # No SVG: it is XML that can carry script and would be served from our origin.
    # Reference only; the enforced allowlist is app/uploads.py ALLOWED_EXTENSIONS.
    UPLOAD_ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "webp"}

    # Private files: lesson resources and product installers. Never under
    # /static and never served by nginx directly - only through a view that
    # checks who is asking. In Docker this is the protected_uploads volume.
    PROTECTED_UPLOADS_DIR = os.environ.get("PROTECTED_UPLOADS_DIR", "/data/protected")

    # Product downloads (app/downloads.py, app/products/routes.py).
    # Installers are far larger than the 8 MB request cap above, so the one
    # admin route that receives them raises the limit for itself only.
    MAX_DOWNLOAD_UPLOAD_BYTES = int(
        os.environ.get("MAX_DOWNLOAD_UPLOAD_BYTES", str(500 * 1024 * 1024))
    )
    # How long an emailed download link works, and how many times. The use
    # cap stops one link being passed around in place of signing up.
    DOWNLOAD_LINK_MAX_AGE = int(os.environ.get("DOWNLOAD_LINK_MAX_AGE", str(7 * 24 * 3600)))
    DOWNLOAD_LINK_MAX_USES = int(os.environ.get("DOWNLOAD_LINK_MAX_USES", "5"))
    # Minimum gap between two link emails to the same address for the same
    # product, so the form cannot be used to flood someone else's inbox.
    DOWNLOAD_REQUEST_COOLDOWN = int(os.environ.get("DOWNLOAD_REQUEST_COOLDOWN", "120"))
    # The sign-off on product landing pages (templates/products/landing.html).
    SITE_OWNER_NAME = os.environ.get("SITE_OWNER_NAME", "Yemi Balogun")
    SITE_OWNER_ROLE = os.environ.get("SITE_OWNER_ROLE", "Automation consultant")
    # The studio's Instagram account: the /reels page's follow link and the footer.
    INSTAGRAM_HANDLE = os.environ.get("INSTAGRAM_HANDLE", "jaybalo_studio")
    INSTAGRAM_PROFILE_URL = f"https://www.instagram.com/{INSTAGRAM_HANDLE}/"
    UPLOAD_ALLOWED_RESOURCE_EXT = {"pdf", "zip"}

    # Short-lived reel hosting for the autoposter (app/reels/routes.py). Off
    # unless a token is set. The cap stays under the edge nginx's 10 MB body limit.
    REEL_HOST_TOKEN = os.environ.get("REEL_HOST_TOKEN")
    REEL_HOST_MAX_BYTES = int(os.environ.get("REEL_HOST_MAX_BYTES", str(9_500_000)))
    REEL_HOST_TTL_HOURS = int(os.environ.get("REEL_HOST_TTL_HOURS", "24"))

    # First-party analytics (app/analytics.py). No cookies, no third party;
    # set ANALYTICS_ENABLED=false to stop recording page views and errors.
    ANALYTICS_ENABLED = _bool_env("ANALYTICS_ENABLED", True)
    ANALYTICS_RETENTION_DAYS = int(os.environ.get("ANALYTICS_RETENTION_DAYS", 180))

    # Rate limiting (Flask-Limiter storage backend)
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")

    # Cookie consent
    COOKIE_CONSENT_NAME = "cookie_consent"
    COOKIE_CONSENT_MAX_AGE = 60 * 60 * 24 * 365  # 1 year


class DevelopmentConfig(BaseConfig):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = _db_url(
        "DATABASE_URL", "postgresql://softstudio:softstudio@localhost:5432/softstudio_dev"
    )
    WTF_CSRF_SSL_STRICT = False


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = _db_url(
        "TEST_DATABASE_URL", "postgresql://softstudio:softstudio@localhost:5432/softstudio_test"
    )
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    MAIL_SUPPRESS_SEND = True


class ProductionConfig(BaseConfig):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    WTF_CSRF_SSL_STRICT = True
    PREFERRED_URL_SCHEME = "https"

    def __init__(self):
        # Fail fast if critical secrets are missing in production.
        required = ["SECRET_KEY", "DATABASE_URL"]
        missing = [k for k in required if not os.environ.get(k)]
        if missing:
            raise RuntimeError(
                f"Missing required production environment variables: {', '.join(missing)}"
            )


config_map = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
    "default": DevelopmentConfig,
}
