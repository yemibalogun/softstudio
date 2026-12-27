"""
The Naija Current Affairs game, at /naija-quiz/.

The game is a separate React project (naija-quiz). Its `npm run publish:site`
writes the finished build into ./web, which is committed here; never edit those
files by hand. This blueprint serves them and confirms Pass payments.

It lives on the website so the game, its payment check and the planned Android
app all share one address. That address is stored in shared links and installed
copies, so it must stay stable.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import requests
from flask import (Blueprint, abort, current_app, jsonify, make_response, redirect, request,
                   send_from_directory, url_for)
from sqlalchemy.exc import IntegrityError

from app.extensions import csrf, db, limiter
from app.models import NaijaQuizPayment

bp = Blueprint("naija_quiz", __name__)

WEB_DIR = Path(__file__).parent / "web"
KEY_PLACEHOLDER = "__FLW_PUBLIC_KEY__"

# The only files served besides the page itself. Types are spelled out because
# Python calls .js "text/javascript", which the edge nginx does not compress.
FILE_TYPES = {
    ".js": "application/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webmanifest": "application/manifest+json",
}

FLUTTERWAVE_VERIFY_URL = "https://api.flutterwave.com/v3/transactions/{id}/verify"
# nca-<plan>-<time>-<random>, made by the game when checkout opens.
TX_REF_RE = re.compile(r"nca-([a-z]+)-[a-z0-9]{4,20}-[a-z0-9]{4,20}")

# A confirmed payment unlocks one Pass. For this long afterwards the same request
# is answered "yes" again, so a player whose connection dropped before the first
# answer arrived (the game retries) still gets the Pass they paid for.
RETRY_WINDOW = timedelta(minutes=15)
ALREADY_USED = "This payment has already been used to unlock a Pass."


def _content_security_policy() -> str:
    """The site-wide policy, plus Flutterwave's checkout on this page only."""
    from app import CONTENT_SECURITY_POLICY

    # api.ravepay.co is Flutterwave's older domain; their checkout still calls it.
    policy = CONTENT_SECURITY_POLICY.replace(
        "script-src 'self';", "script-src 'self' https://checkout.flutterwave.com;"
    )
    return (
        f"{policy} frame-src https://*.flutterwave.com; "
        "connect-src 'self' https://*.flutterwave.com https://*.myflutterwave.com https://api.ravepay.co;"
    )


# ---- links that open the Android app (Android App Links) ----
ANDROID_PACKAGE = "com.jaybalostudio.naijaca"
# SHA-256 fingerprint of the *app signing key*, from Play Console > App integrity >
# App signing. Google Play re-signs the app, so the upload key's is no use here.
# It is public, not a secret. While this is empty, assetlinks.json answers 404
# and duel links simply open the website.
ANDROID_CERT_SHA256: list[str] = [
    "67:40:B8:15:25:BA:59:05:FD:5F:AC:1D:05:27:C6:94:87:C3:9F:C6:F1:4F:9D:FD:C9:7F:A2:03:4B:AC:93:6B",
]


@bp.route("/.well-known/assetlinks.json")
@limiter.exempt
def assetlinks():
    """Tells Android that the app may open this site's links. It must not redirect."""
    if not ANDROID_CERT_SHA256:
        abort(404)
    response = jsonify([{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": ANDROID_PACKAGE,
            "sha256_cert_fingerprints": ANDROID_CERT_SHA256,
        },
    }])
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@bp.route("/naija-quiz/c")
@limiter.exempt
def duel_link():
    """
    Where duel links point: /naija-quiz/c#/duel?... The app claims exactly this
    address, so other game links keep opening in the browser. Everyone else
    gets the game itself, which reads the duel after the # (browsers never send
    that here). It is not a redirect: some apps don't follow one when they make
    a link preview, and showed duel links without the picture.
    """
    return index()


# Exempt from the sitewide 200-an-hour limit: a campus or a mobile network can
# put thousands of players behind one IP address.
@bp.route("/naija-quiz/privacy")
def privacy():
    """The address people guess for the game's privacy policy."""
    return redirect(url_for("legal.privacy_naija_current_affairs"), code=301)


@bp.route("/naija-quiz/")
@limiter.exempt
def index():
    page = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    # Payments stay off, and say so, unless both keys are set.
    ready = current_app.config["NAIJA_QUIZ_FLW_SECRET_KEY"]
    key = (current_app.config["NAIJA_QUIZ_FLW_PUBLIC_KEY"] or "") if ready else ""
    response = make_response(page.replace(KEY_PLACEHOLDER, escape(key)))
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Content-Security-Policy"] = _content_security_policy()
    return response


@bp.route("/naija-quiz/<path:filename>")
@limiter.exempt
def file(filename):
    mimetype = FILE_TYPES.get(Path(filename).suffix)
    if mimetype is None:
        abort(404)
    current = _current_build_of(filename)
    if current is not None:
        # A page loaded before the last deploy asks for the old build's
        # hashed file, which is gone. Send it to this build's, unstored, so
        # the game still loads instead of showing up unstyled.
        response = redirect(url_for("naija_quiz.file", filename=current), code=302)
        response.headers["Cache-Control"] = "no-store"
        return response
    response = send_from_directory(WEB_DIR, filename, mimetype=mimetype)
    # Names in assets/ contain a hash of their content, so they never change.
    response.headers["Cache-Control"] = (
        "public, max-age=31536000, immutable" if filename.startswith("assets/") else "public, max-age=86400"
    )
    if mimetype.startswith("image/"):
        # Flutterwave's checkout shows our logo, loading it from their domain.
        response.headers["Access-Control-Allow-Origin"] = "*"
    return response


_BUILD_ASSET_RE = re.compile(r"^assets/(index)-[A-Za-z0-9_-]+\.(css|js)$")


def _current_build_of(filename: str) -> str | None:
    """
    For a missing hashed entry file of an older build (assets/index-<old>.css),
    this build's file of the same kind; None when the file exists or is not one.
    """
    match = _BUILD_ASSET_RE.match(filename)
    if match is None or (WEB_DIR / filename).is_file():
        return None
    stem, suffix = match.groups()
    found = sorted((WEB_DIR / "assets").glob(f"{stem}-*.{suffix}"))
    return f"assets/{found[0].name}" if len(found) == 1 else None


def _refuse(status: int, message: str):
    return jsonify({"ok": False, "error": message}), status


@bp.route("/naija-quiz/verify-payment", methods=["POST"])
@csrf.exempt  # no login or cookie involved; Flutterwave's answer is what counts
@limiter.limit("120 per hour")
def verify_payment():
    """
    Ask Flutterwave whether a payment is real before the game grants a Pass.

    Nothing the browser says about price or status is trusted: the plan comes
    from our own reference, and its price from passes.json. Each payment is
    recorded, so it unlocks one Pass only.
    """
    secret = current_app.config["NAIJA_QUIZ_FLW_SECRET_KEY"]
    if not secret:
        return _refuse(503, "Payments are not set up on the server yet.")

    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    transaction_id = str(body.get("transaction_id") or "")
    tx_ref = body.get("tx_ref")
    if not re.fullmatch(r"[0-9]{1,20}", transaction_id) or not isinstance(tx_ref, str):
        return _refuse(400, "Missing payment details.")

    passes = json.loads((WEB_DIR / "passes.json").read_text(encoding="utf-8"))
    match = TX_REF_RE.fullmatch(tx_ref)
    plan = passes["plans"].get(match.group(1)) if match else None
    if plan is None:
        return _refuse(400, "Unknown payment reference.")

    # Seen before: answer without asking Flutterwave again.
    earlier = NaijaQuizPayment.query.filter_by(transaction_id=transaction_id).first()
    if earlier is not None:
        return _answer_again(earlier, tx_ref)

    try:
        reply = requests.get(
            FLUTTERWAVE_VERIFY_URL.format(id=transaction_id),
            headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"},
            timeout=(5, 15),
        )
    except requests.RequestException:
        current_app.logger.warning("Flutterwave could not be reached to verify %s", tx_ref)
        return _refuse(502, "Couldn't reach Flutterwave. Please try again.")

    paid = _paid_amount(reply, tx_ref, plan["amount"], passes["currency"])
    if paid is None:
        current_app.logger.warning("payment %s not confirmed (HTTP %s)", tx_ref, reply.status_code)
        return _refuse(402, "This payment could not be confirmed.")

    record = NaijaQuizPayment(
        transaction_id=transaction_id, tx_ref=tx_ref, plan=match.group(1),
        days=plan["days"], amount=paid, currency=passes["currency"],
    )
    db.session.add(record)
    try:
        db.session.commit()
    except IntegrityError:
        # Another request recorded the same payment a moment ago.
        db.session.rollback()
        return _answer_again(NaijaQuizPayment.query.filter_by(transaction_id=transaction_id).one(), tx_ref)
    return jsonify({"ok": True, "plan": record.plan, "days": record.days})


def _answer_again(record: NaijaQuizPayment, tx_ref: str):
    """A payment already used: "yes" again only for the same checkout, and only briefly."""
    confirmed = record.created_at
    if confirmed.tzinfo is None:  # SQLite (the tests) drops the time zone
        confirmed = confirmed.replace(tzinfo=timezone.utc)
    if record.tx_ref == tx_ref and datetime.now(timezone.utc) - confirmed <= RETRY_WINDOW:
        return jsonify({"ok": True, "plan": record.plan, "days": record.days})
    current_app.logger.warning("payment %s offered again for %s", record.transaction_id, tx_ref)
    return _refuse(409, ALREADY_USED)


def _paid_amount(reply, tx_ref: str, price: int, currency: str) -> float | None:
    """
    Flutterwave's checklist: our reference, successful, right currency, enough
    money. Returns the amount paid, or None if any of it fails.
    """
    try:
        answer = reply.json()
        payment = answer["data"]
        amount = float(payment["amount"])
        ok = (
            reply.ok
            and answer["status"] == "success"
            and payment["status"] == "successful"
            and payment["tx_ref"] == tx_ref
            and payment["currency"] == currency
            and amount >= price
        )
    except (ValueError, KeyError, TypeError):
        return None
    return amount if ok else None
