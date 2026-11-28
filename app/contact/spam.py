"""
Spam filtering for the contact form.

Written against what actually arrived (Nov 2026): 219 copies of one casino
link from "Matthewglacy", keyboard-mash from "Kennethelush", and SEO pitches
carrying three to six links. A flagged inquiry is not thrown away - it is
kept in the admin's Spam view, where it can be restored - but it sends no
email: no notification to us, and no confirmation to an address the bot
typed in, which is usually a real stranger's.

Bots that fill the hidden honeypot field are still dropped outright
(app/contact/routes.py); everything here is for bots that get past it.
"""
import re
import time
from datetime import timedelta

from flask import current_app
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.extensions import db
from app.models import ProjectInquiry, utcnow

# No person reads a form and fills its required fields this fast.
MIN_FILL_SECONDS = 3

_URL_RE = re.compile(r"https?://|www\.", re.I)
MAX_LINKS = 2
# Keyboard-mash: alphabetic runs this long are almost never English words
# ("internationalization" is 20), and two of them never are.
_MASH_RE = re.compile(r"\b[^\W\d_]{18,}\b")
# Random session/tracking strings glued into the message.
_TOKEN_RE = re.compile(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{30,}\b")
_KEYWORDS_RE = re.compile(
    r"\b(?:jackpot|casino|betting|gambling|viagra|cialis|porn|escort|lottery|"
    r"forex signals?|crypto (?:giveaway|airdrop))\b",
    re.I,
)
DUPLICATE_WINDOW = timedelta(days=7)

_SALT = "contact-form-rendered-at"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=_SALT)


def render_token() -> str:
    """Signed 'when this form was shown'. Put in a hidden field on GET."""
    return _serializer().dumps(int(time.time()))


def seconds_since_render(token: str | None) -> float | None:
    """How long ago the form was shown, or None if the token is missing or forged."""
    if not token:
        return None
    try:
        rendered = _serializer().loads(token)
    except BadSignature:
        return None
    return time.time() - float(rendered) if isinstance(rendered, (int, float)) else None


def spam_reason(description: str, other_text: str, render_age: float | None) -> str | None:
    """
    Why this submission looks automated, or None. `other_text` is the other
    free-text fields joined; `render_age` comes from seconds_since_render().
    """
    if render_age is None:
        return "form token missing"
    if render_age < MIN_FILL_SECONDS:
        return "submitted too fast"
    return content_spam_reason(description, other_text)


def content_spam_reason(description: str, other_text: str = "",
                        exclude_id: int | None = None) -> str | None:
    """The checks that need only the message - also used to sort old inquiries."""
    description = description or ""
    text = f"{description}\n{other_text or ''}"
    if len(_URL_RE.findall(text)) > MAX_LINKS:
        return "too many links"
    if _KEYWORDS_RE.search(text):
        return "spam keywords"
    if _TOKEN_RE.search(_URL_RE.sub(" ", text)):
        return "random token"
    if len(_MASH_RE.findall(text)) >= 2:
        return "keyboard mash"
    if description.strip():
        earlier = ProjectInquiry.query.filter(
            ProjectInquiry.project_description == description,
            ProjectInquiry.created_at >= utcnow() - DUPLICATE_WINDOW,
        )
        if exclude_id is not None:   # sorting old rows: compare only with earlier ones
            earlier = earlier.filter(ProjectInquiry.id < exclude_id)
        if earlier.first():
            return "duplicate message"
    return None


def prune_spam(older_than_days: int = 30) -> int:
    """Spam is kept a month in case something real was caught, then deleted."""
    cutoff = utcnow() - timedelta(days=older_than_days)
    removed = ProjectInquiry.query.filter(
        ProjectInquiry.is_spam.is_(True), ProjectInquiry.created_at < cutoff
    ).delete(synchronize_session=False)
    db.session.commit()
    return removed
