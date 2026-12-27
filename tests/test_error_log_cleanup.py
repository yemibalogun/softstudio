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


# ---------------------------------------------------------------------
# Second pass, from the log on 27 Dec 2026
# ---------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    "/login/jest.config.js.stage",
    "/services/tokens.txt-hotfix",
    "/register/ssh/id_rsa_new",
    "/register/id_dsa.archived",
    "/register/client_secret.json_backup",
    "/naija-quiz/assets/index-JofsWDgR.js.map",
])
def test_suffixed_secret_probes_are_not_logged(app, path):
    with app.test_request_context():
        assert is_reportable_404(path, b"", None) is False


@pytest.mark.parametrize("path", ["/blog/tokens-explained", "/blog/a-deleted-post"])
def test_ordinary_slugs_are_still_logged(app, path):
    with app.test_request_context():
        assert is_reportable_404(path, b"", None) is True


def test_quiz_privacy_address_goes_to_the_policy(client):
    resp = client.get("/naija-quiz/privacy")
    assert resp.status_code == 301
    assert resp.headers["Location"].endswith("/privacy/naija-current-affairs")


@pytest.fixture()
def quiz_product(db):
    from app.models import Product
    fields = {c.name for c in Product.__table__.columns}
    data = {"name": "Naija Current Affairs", "slug": "naija-current-affairs", "published": True}
    for col in Product.__table__.columns:
        if not col.nullable and col.default is None and col.server_default is None \
                and not col.primary_key and col.name not in data:
            data[col.name] = "x"
    product = Product(**{k: v for k, v in data.items() if k in fields})
    db.session.add(product)
    db.session.commit()
    return product


@pytest.mark.parametrize("path", ["/products/n", "/products/naija-c", "/products/naija-quiz"])
def test_cut_short_and_alias_product_links_redirect(client, quiz_product, path):
    resp = client.get(path)
    assert resp.status_code == 301
    assert resp.headers["Location"].endswith("/products/naija-current-affairs")


def test_an_unknown_product_is_still_a_404(client, quiz_product):
    assert client.get("/products/tiger-nut-plain").status_code == 404


def test_resolve_all_clears_the_list_and_recurrences_reopen(app, client, db, admin_user):
    from app.analytics import record_error
    from tests.conftest import login
    with app.test_request_context("/old"):
        record_error(ErrorEvent.KIND_NOT_FOUND, "404 Not Found: /old", status_code=404)
        record_error(ErrorEvent.KIND_SECURITY, "429 Rate limited: /x", status_code=429)
    login(client, admin_user.email, "correcthorsebattery")

    resp = client.post("/admin/errors/resolve-all", data={"kind": "not_found"})
    assert resp.status_code == 302
    assert ErrorEvent.query.filter_by(resolved=False).count() == 1   # only the 404s

    client.post("/admin/errors/resolve-all", data={})
    assert ErrorEvent.query.filter_by(resolved=False).count() == 0

    with app.test_request_context("/old"):
        record_error(ErrorEvent.KIND_NOT_FOUND, "404 Not Found: /old", status_code=404)
    assert ErrorEvent.query.filter_by(resolved=False).count() == 1   # came back by itself
