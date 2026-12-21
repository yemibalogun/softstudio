"""
Fixes for what the admin error log showed in December 2026: bot noise that
still got through as "broken links", addresses people guess, a stale quiz
asset after a deploy, and contact-form text lost to an expired token.
"""
import pytest

from app.analytics import is_reportable_404
from app.models import ErrorEvent

SITE = "http://localhost:8000"  # SITE_URL in tests/conftest.py


@pytest.mark.parametrize("path, referrer", [
    # double-encoded dotfile probes, with the Referer faked as themselves
    ("/%2Egit/index", "http://www.localhost:8000/%252Egit/index"),
    ("/%2Egit/HEAD", SITE + "/%252Egit/HEAD"),
    # same, with a doubled slash and an explicit port
    ("/env", "http://localhost:8000:80//env"),
    # Laravel Livewire probes under real sections of ours
    ("/register/livewire/update", SITE + "/register/livewire/update"),
    ("/login/livewire/update", SITE + "/login/livewire/update"),
    # robots.txt asked for inside a folder
    ("/blog/robots.txt", "https://elsewhere.example/wp-login.php"),
    # a quoted URL scraped out of markup
    ('/"/static/js/motion-init.js"', SITE + "/%22/static/js/motion-init.js%22"),
    # a JS empty value
    ("/null", SITE + "/"),
    # crawlers walking our robots.txt Disallow lines
    ("/payments/", SITE + "/robots.txt"),
    ("/account/", SITE + "/robots.txt"),
    # tokens that do not decode
    ("/unsubscribe/forged-token", None),
])
def test_bot_noise_is_not_logged_as_a_broken_link(app, path, referrer):
    with app.test_request_context():
        assert is_reportable_404(path, b"", referrer) is False


@pytest.mark.parametrize("path, referrer", [
    ("/blog/a-deleted-post", None),               # a section we really have
    ("/some-page", SITE + "/about"),              # one of our pages links to it
])
def test_real_broken_links_are_still_logged(app, path, referrer):
    with app.test_request_context():
        assert is_reportable_404(path, b"", referrer) is True


@pytest.mark.parametrize("path, target", [
    ("/about/team", "/about"),
    ("/about/contact", "/contact/"),
    ("/auth", "/auth/login"),
])
def test_guessed_addresses_redirect_to_the_real_page(client, path, target):
    resp = client.get(path)
    assert resp.status_code == 301
    assert resp.headers["Location"].endswith(target)


def test_account_root_goes_to_the_profile(client, user):
    from tests.conftest import login
    login(client, user.email, "correcthorsebattery")
    resp = client.get("/account/")
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/account/profile")


def test_favicon_png_is_served(client):
    resp = client.get("/favicon.png")
    assert resp.status_code == 200 and resp.mimetype == "image/png"


def test_an_old_quiz_build_asset_points_to_the_current_one(client):
    from app.naija_quiz.routes import WEB_DIR
    css = next((WEB_DIR / "assets").glob("index-*.css")).name
    resp = client.get("/naija-quiz/assets/index-OldBuild1.css")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/naija-quiz/assets/{css}")
    assert resp.headers["Cache-Control"] == "no-store"
    assert client.get(f"/naija-quiz/assets/{css}").status_code == 200
    # anything else that is missing is still a 404
    assert client.get("/naija-quiz/assets/other-OldBuild1.css").status_code == 404


def test_an_expired_contact_token_keeps_what_was_typed(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        resp = client.post("/contact/", data={
            "name": "Jane Doe", "email": "jane@example.com", "project_type": "automation",
            "project_description": "Our intake is on paper and we want it automated.",
            "csrf_token": "stale",
        })
    finally:
        app.config["WTF_CSRF_ENABLED"] = False
    assert resp.status_code == 400
    page = resp.get_data(as_text=True)
    assert "Our intake is on paper and we want it automated." in page
    assert "press Send again" in page
    assert ErrorEvent.query.filter_by(status_code=400).count() == 1
