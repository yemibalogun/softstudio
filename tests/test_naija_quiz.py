"""The Naija Current Affairs game at /naija-quiz/ and its payment check."""
import json
import re

import pytest
import requests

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
