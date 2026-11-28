"""
The contact form's spam filter and its rate limit.

Built from the 238 inquiries on production on 2026-11-28, 229 of them
automated: 219 copies of one casino link, keyboard-mash, and link-stuffed SEO
pitches. Spam is kept for review but sends no email - each one used to email
us and a stranger whose address the bot typed in.
"""
import time

import pytest

from app.contact import spam
from app.extensions import mail
from app.models import ProjectInquiry
from tests.conftest import login

REAL = "We run a clinic and our patient intake is still on paper. Can you automate it?"
JACKPOT = ("Take a Leap of Faith and Land the $150,000,000 Jackpot $>$>$>$> https://1borsa.com/dlqh9 "
           "Session ID: p7kv3l7j1z9i4g0bn7hl1x1f9c1f6u2ao0ue9e1p5s0v5c4am6mo3v7z4k4p5s0np0nc6c5x5n9")
MASH = ("Jfeuwgduwefhw fuhefyugewfhqwyfuewu uwqduiqwhfqefhwduhwfe uwhidwdfefue jaybalostudio.com "
        "Jfeuwgduwefhw fuhefyugewfhqwyfuewu")
SEO = ("Hi, I took a quick look at your site. See https://a.example/1, https://a.example/2 "
       "and https://a.example/3 for our free audit.")


def _token(age_seconds=30):
    """A render stamp from `age_seconds` ago, as the form would carry."""
    return spam._serializer().dumps(int(time.time()) - age_seconds)


def _submit(client, description=REAL, *, token="aged", email="jane@example.com", **extra):
    data = {"name": "Jane Doe", "email": email, "project_type": "automation",
            "project_description": description, "website": ""}
    if token == "aged":
        data["rendered_at"] = _token()
    elif token:
        data["rendered_at"] = token
    data.update(extra)
    with mail.record_messages() as outbox:
        resp = client.post("/contact/", data=data)
    return resp, outbox


# ---------------------------------------------------------------------
# What gets through, and what is caught
# ---------------------------------------------------------------------

def test_a_real_inquiry_goes_through_and_sends_both_emails(client):
    resp, outbox = _submit(client)
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/contact/success")
    inquiry = ProjectInquiry.query.one()
    assert inquiry.is_spam is False and inquiry.spam_reason is None
    assert len(outbox) == 2, "notification to us and confirmation to the sender"


def test_one_or_two_links_are_fine(client):
    _submit(client, REAL + " Our site is https://clinic.example and the form is "
                           "https://clinic.example/intake")
    assert ProjectInquiry.query.one().is_spam is False


@pytest.mark.parametrize("description,reason", [
    (JACKPOT, "spam keywords"),
    (MASH, "keyboard mash"),
    (SEO, "too many links"),
    ("Hello, session p7kv3l7j1z9i4g0bn7hl1x1f9c1f6u2ao0ue9e1 attached", "random token"),
])
def test_bot_messages_are_kept_as_spam_and_email_nobody(client, description, reason):
    resp, outbox = _submit(client, description)
    assert resp.headers["Location"].endswith("/contact/success"), "same reply as a real one"
    inquiry = ProjectInquiry.query.one()
    assert inquiry.is_spam is True and inquiry.spam_reason == reason
    assert outbox == [], "no email to us, none to the address the bot typed"


def test_the_same_message_twice_is_a_duplicate(client):
    _submit(client, email="a@example.com")
    _, outbox = _submit(client, email="b@example.com")
    second = ProjectInquiry.query.order_by(ProjectInquiry.id.desc()).first()
    assert second.is_spam and second.spam_reason == "duplicate message"
    assert outbox == []


def test_a_submission_seconds_after_the_page_loaded_is_a_script(client):
    _, outbox = _submit(client, token=_token(age_seconds=1))
    assert ProjectInquiry.query.one().spam_reason == "submitted too fast"
    assert outbox == []


@pytest.mark.parametrize("token", [None, "forged-token"])
def test_a_missing_or_forged_render_stamp_is_spam(client, token):
    _submit(client, token=token)
    assert ProjectInquiry.query.one().spam_reason == "form token missing"


def test_the_page_carries_a_render_stamp(client):
    html = client.get("/contact/").data.decode()
    assert 'name="rendered_at"' in html
    assert spam.seconds_since_render(
        html.split('name="rendered_at"', 1)[1].split('value="', 1)[1].split('"', 1)[0]
    ) is not None


def test_the_honeypot_still_drops_outright(client):
    _, outbox = _submit(client, website="http://spam.example")
    assert ProjectInquiry.query.count() == 0 and outbox == []


# ---------------------------------------------------------------------
# The rate limit counts sending only
# ---------------------------------------------------------------------

@pytest.fixture()
def limited_client(monkeypatch):
    """An app with the rate limiter on (TestingConfig turns it off)."""
    import app as app_module
    from app import create_app
    from app.extensions import db as _db

    from app.extensions import limiter

    # Patch the class the factory actually uses: tests/test_config.py reloads
    # app.config, so app.config.TestingConfig may be a newer copy.
    monkeypatch.setattr(app_module.config_map["testing"], "RATELIMIT_ENABLED", True)
    limited_app = create_app("testing")
    # The limiter is one shared object: state left by earlier apps in the run
    # must not decide this test, so switch it on and start from zero.
    limiter.enabled = True
    limiter.reset()
    with limited_app.app_context():
        _db.create_all()
        yield limited_app.test_client()
        _db.session.remove()
        _db.drop_all()
    limiter.reset()
    monkeypatch.undo()
    create_app("testing")   # leave the shared limiter switched off again
    limiter.enabled = False


def test_viewing_the_page_is_never_rate_limited(limited_client):
    for _ in range(12):
        assert limited_client.get("/contact/").status_code == 200


def test_sending_is_limited_to_five_an_hour(limited_client):
    statuses = [_submit(limited_client, f"{REAL} ({n})", email=f"p{n}@example.com")[0]
                .status_code for n in range(7)]
    assert statuses[:5] == [302] * 5
    assert statuses[5:] == [429, 429]
    assert limited_client.get("/contact/").status_code == 200, "a limited sender can still read the page"


# ---------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------

def _admin(client):
    login(client, "admin@example.com", "correcthorsebattery")


def test_spam_stays_out_of_the_inbox_and_the_counts(client, admin_user):
    _submit(client, email="real@example.com")
    _submit(client, JACKPOT, email="bot@example.com")
    _admin(client)
    inbox = client.get("/admin/inquiries").data.decode()
    assert "real@example.com" in inbox and "bot@example.com" not in inbox
    assert "Spam (1)" in inbox
    caught = client.get("/admin/inquiries?view=spam").data.decode()
    assert "bot@example.com" in caught and "spam keywords" in caught


def test_restoring_and_deleting_spam(client, admin_user):
    _submit(client, JACKPOT, email="bot@example.com")
    _submit(client, SEO, email="pitch@example.com")
    _admin(client)
    pitch = ProjectInquiry.query.filter_by(email="pitch@example.com").one()
    with mail.record_messages() as outbox:
        client.post(f"/admin/inquiries/{pitch.id}/not-spam")
    assert outbox == [], "restoring sends nothing after the fact"
    assert ProjectInquiry.query.filter_by(email="pitch@example.com").one().is_spam is False

    client.post("/admin/inquiries/delete-spam")
    assert [i.email for i in ProjectInquiry.query.all()] == ["pitch@example.com"]


def test_spam_admin_actions_are_admin_only(client, user):
    _submit(client, JACKPOT)
    login(client, "student@example.com", "correcthorsebattery")
    assert client.post("/admin/inquiries/delete-spam").status_code == 403
    assert ProjectInquiry.query.count() == 1


def test_old_spam_is_pruned_weekly(app, db):
    from datetime import timedelta
    from app.models import utcnow
    db.session.add_all([
        ProjectInquiry(name="Old bot", email="o@example.com", project_description="x",
                       is_spam=True, created_at=utcnow() - timedelta(days=40)),
        ProjectInquiry(name="Old real", email="r@example.com", project_description="y",
                       created_at=utcnow() - timedelta(days=40)),
    ])
    db.session.commit()
    out = app.test_cli_runner().invoke(args=["prune-analytics"]).output
    assert "1 spam inquir(ies) older than 30 days removed." in out
    assert [i.name for i in ProjectInquiry.query.all()] == ["Old real"]
