"""The Naija Current Affairs game at /naija-quiz/ and its payment check."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest
import requests

from app.models import NaijaQuizPayment
from app.naija_quiz import routes

SECRET = "FLWSECK-not-a-real-key"
PUBLIC = "FLWPUBK-not-a-real-key"
REF = "nca-monthly-abcd1234-wxyz5678"


@pytest.fixture()
def keys(app):
    app.config["NAIJA_QUIZ_FLW_PUBLIC_KEY"] = PUBLIC
    app.config["NAIJA_QUIZ_FLW_SECRET_KEY"] = SECRET


class Reply:
    def __init__(self, body, status_code=200):
        self.body, self.status_code, self.ok = body, status_code, status_code < 400

    def json(self):
        if self.body is None:
            raise ValueError("not JSON")
        return self.body


def flutterwave(monkeypatch, reply=None, **changes):
    """Make Flutterwave answer with a good ₦1,500 payment, altered by `changes`."""
    payment = {"status": "successful", "tx_ref": REF, "currency": "NGN", "amount": 1500, **changes}
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if isinstance(reply, Exception):
            raise reply
        return reply or Reply({"status": "success", "data": payment})

    monkeypatch.setattr(routes.requests, "get", get)
    return calls


def verify(client, **changes):
    return client.post("/naija-quiz/verify-payment", json={"transaction_id": 123, "tx_ref": REF, **changes})


# ------------------------------------------------------------------ the page

def test_the_page_and_every_file_it_names_are_served(client):
    page = client.get("/naija-quiz/")
    assert page.status_code == 200
    names = re.findall(r'(?:src|href)="\./([^"]+)"', page.text)
    assert len(names) >= 4
    for name in names:
        assert client.get(f"/naija-quiz/{name}").status_code == 200, name


def test_the_address_without_a_slash_redirects(client):
    response = client.get("/naija-quiz")
    assert response.status_code in (301, 308)
    assert response.location.endswith("/naija-quiz/")


# ------------------------------------------------------------------ duel links and the Android app

def test_a_duel_link_leads_to_the_game(client):
    response = client.get("/naija-quiz/c?fbclid=x")
    # Not a redirect: link previews must find the share picture right here.
    assert response.status_code == 200
    assert 'property="og:image"' in response.text
    game = client.get("/naija-quiz/")
    assert response.data == game.data
    assert response.headers["Content-Security-Policy"] == game.headers["Content-Security-Policy"]


def test_the_app_is_not_announced_without_its_fingerprint(client, monkeypatch):
    monkeypatch.setattr(routes, "ANDROID_CERT_SHA256", [])
    assert client.get("/.well-known/assetlinks.json").status_code == 404


def test_the_app_may_open_our_links(client, monkeypatch):
    monkeypatch.setattr(routes, "ANDROID_CERT_SHA256", ["TEST"])
    response = client.get("/.well-known/assetlinks.json")
    assert response.status_code == 200
    assert response.mimetype == "application/json"
    [statement] = response.json
    assert statement["relation"] == ["delegate_permission/common.handle_all_urls"]
    assert statement["target"] == {
        "namespace": "android_app",
        "package_name": "com.jaybalostudio.naijaca",
        "sha256_cert_fingerprints": ["TEST"],
    }


def test_fingerprints_look_like_sha256():
    for fingerprint in routes.ANDROID_CERT_SHA256:
        assert re.fullmatch(r"([0-9A-F]{2}:){31}[0-9A-F]{2}", fingerprint)


def test_scripts_use_the_type_nginx_compresses(client):
    script = re.search(r'src="\./(assets/[^"]+\.js)"', client.get("/naija-quiz/").text).group(1)
    response = client.get(f"/naija-quiz/{script}")
    assert response.mimetype == "application/javascript"
    assert "immutable" in response.headers["Cache-Control"]
    assert client.get("/naija-quiz/").headers["Cache-Control"] == "no-cache"


@pytest.mark.parametrize("name", ["index.html", "passes.json", "../routes.py", "%2e%2e/routes.py", "assets/nope.js"])
def test_nothing_else_is_served(client, name):
    assert client.get(f"/naija-quiz/{name}").status_code == 404


def test_only_this_page_may_load_flutterwave(client):
    policy = client.get("/naija-quiz/").headers["Content-Security-Policy"]
    assert "script-src 'self' https://checkout.flutterwave.com;" in policy
    assert "frame-src https://*.flutterwave.com;" in policy
    assert policy.count("script-src") == 1
    assert "flutterwave" not in client.get("/").headers["Content-Security-Policy"]


def test_flutterwave_may_show_the_logo_but_nothing_else_is_shared(client):
    assert client.get("/naija-quiz/icon.svg").headers["Access-Control-Allow-Origin"] == "*"
    assert "Access-Control-Allow-Origin" not in client.get("/naija-quiz/").headers


def test_many_players_behind_one_address_are_not_locked_out():
    from app import create_app
    from app.config import TestingConfig, config_map

    class Limited(TestingConfig):
        RATELIMIT_ENABLED = True
        ANALYTICS_ENABLED = False

    config_map["limited"] = Limited
    try:
        client = create_app("limited").test_client()
        assert {client.get("/naija-quiz/icon.svg").status_code for _ in range(210)} == {200}
        assert {client.get("/naija-quiz/").status_code for _ in range(210)} == {200}
    finally:
        del config_map["limited"]


# ------------------------------------------------------------------ the keys

def test_the_public_key_reaches_the_page_and_the_secret_never_does(client, keys):
    page = client.get("/naija-quiz/").text
    assert f'content="{PUBLIC}"' in page
    assert SECRET not in page


def test_payments_are_off_without_both_keys(app, client):
    app.config["NAIJA_QUIZ_FLW_PUBLIC_KEY"] = PUBLIC
    app.config["NAIJA_QUIZ_FLW_SECRET_KEY"] = None
    page = client.get("/naija-quiz/").text
    assert PUBLIC not in page and routes.KEY_PLACEHOLDER not in page
    assert verify(client).status_code == 503


def test_no_key_is_committed_in_the_build():
    for path in routes.WEB_DIR.rglob("*"):
        if path.is_file():
            assert not re.search(r"FLW(PUBK|SECK)(_TEST)?-\w", path.read_text(encoding="utf-8")), path


# ------------------------------------------------------------- verify-payment

def test_a_real_payment_grants_the_plan_it_was_for(client, keys, monkeypatch):
    calls = flutterwave(monkeypatch)
    response = verify(client)
    assert response.status_code == 200
    assert response.json == {"ok": True, "plan": "monthly", "days": 30}
    url, kwargs = calls[0]
    assert url == "https://api.flutterwave.com/v3/transactions/123/verify"
    assert kwargs["headers"]["Authorization"] == f"Bearer {SECRET}"


@pytest.mark.parametrize("changes", [
    {"status": "failed"},
    {"status": "pending"},
    {"currency": "USD"},
    {"amount": 1499},
    {"amount": None},
    {"tx_ref": "nca-monthly-someone-elses1"},
])
def test_a_payment_that_does_not_match_is_refused(client, keys, monkeypatch, changes):
    flutterwave(monkeypatch, **changes)
    assert verify(client).status_code == 402


@pytest.mark.parametrize("reply", [
    Reply({"status": "error", "data": None}, 400),
    Reply(None, 500),
    Reply([]),
])
def test_an_odd_answer_from_flutterwave_is_refused(client, keys, monkeypatch, reply):
    flutterwave(monkeypatch, reply)
    assert verify(client).status_code == 402


def test_flutterwave_being_down_can_be_retried(client, keys, monkeypatch):
    # The game retries on 502 and gives up on anything else.
    flutterwave(monkeypatch, requests.ConnectionError("down"))
    assert verify(client).status_code == 502


# ------------------------------------------------------- one payment, one Pass

def test_a_confirmed_payment_is_recorded_without_personal_details(client, keys, monkeypatch):
    flutterwave(monkeypatch, amount=1500.0)
    assert verify(client).status_code == 200
    record = NaijaQuizPayment.query.one()
    assert (record.transaction_id, record.tx_ref, record.plan, record.days) == ("123", REF, "monthly", 30)
    assert (float(record.amount), record.currency) == (1500.0, "NGN")
    assert not {"email", "name", "customer"} & set(NaijaQuizPayment.__table__.columns.keys())


def test_a_refused_payment_is_not_recorded(client, keys, monkeypatch):
    flutterwave(monkeypatch, status="failed")
    assert verify(client).status_code == 402
    assert NaijaQuizPayment.query.count() == 0


def test_a_payment_cannot_unlock_a_second_pass(client, db, keys, monkeypatch):
    calls = flutterwave(monkeypatch)
    assert verify(client).status_code == 200
    _age_records(db, minutes=16)
    again = verify(client)
    assert again.status_code == 409
    assert again.json == {"ok": False, "error": routes.ALREADY_USED}
    assert len(calls) == 1  # refused without asking Flutterwave again


def test_the_same_checkout_retrying_soon_after_still_gets_its_pass(client, db, keys, monkeypatch):
    # The game retries when the first answer is lost on a bad connection.
    calls = flutterwave(monkeypatch)
    first = verify(client)
    _age_records(db, minutes=14)
    second = verify(client)
    assert second.status_code == 200 and second.json == first.json
    assert len(calls) == 1
    assert NaijaQuizPayment.query.count() == 1


def test_someone_elses_reference_cannot_reuse_a_payment(client, keys, monkeypatch):
    flutterwave(monkeypatch)
    assert verify(client).status_code == 200
    assert verify(client, tx_ref="nca-monthly-other123-copy4567").status_code == 409


def test_two_requests_racing_with_one_payment_unlock_one_pass(client, db, keys, monkeypatch):
    # The other request records the payment while this one waits for Flutterwave.
    def get(url, **kwargs):
        db.session.add(NaijaQuizPayment(transaction_id="123", tx_ref="nca-monthly-other123-copy4567", plan="monthly",
                                        days=30, amount=1500, currency="NGN"))
        db.session.commit()
        return Reply({"status": "success", "data": {"status": "successful", "tx_ref": REF, "currency": "NGN", "amount": 1500}})

    monkeypatch.setattr(routes.requests, "get", get)
    assert verify(client).status_code == 409
    assert NaijaQuizPayment.query.count() == 1


def _age_records(db, minutes):
    for record in NaijaQuizPayment.query.all():
        record.created_at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
    db.session.commit()


@pytest.mark.parametrize("changes", [
    {"transaction_id": "1/../../transfers"},
    {"transaction_id": None},
    {"transaction_id": "१२३"},
    {"tx_ref": None},
    {"tx_ref": "nca-lifetime-abcd1234-wxyz5678"},
    {"tx_ref": REF + "\n"},
])
def test_bad_requests_never_reach_flutterwave(client, keys, monkeypatch, changes):
    calls = flutterwave(monkeypatch)
    assert verify(client, **changes).status_code == 400
    assert calls == []


def test_a_body_that_is_not_an_object_is_refused(client, keys):
    for body in ("[]", "null", "nonsense", ""):
        response = client.post("/naija-quiz/verify-payment", data=body, content_type="application/json")
        assert response.status_code == 400


def test_the_price_list_is_the_one_the_game_shows():
    passes = json.loads((routes.WEB_DIR / "passes.json").read_text(encoding="utf-8"))
    assert passes["currency"] == "NGN"
    assert set(passes["plans"]) == {"weekly", "monthly", "exam"}
    assert all(p["amount"] > 0 and p["days"] > 0 for p in passes["plans"].values())
