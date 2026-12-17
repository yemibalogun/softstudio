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
from html import escape
from pathlib import Path

import requests
from flask import Blueprint, abort, current_app, jsonify, make_response, request, send_from_directory

from app.extensions import csrf, limiter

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


# Exempt from the sitewide 200-an-hour limit: a campus or a mobile network can
# put thousands of players behind one IP address.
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
    response = send_from_directory(WEB_DIR, filename, mimetype=mimetype)
    # Names in assets/ contain a hash of their content, so they never change.
    response.headers["Cache-Control"] = (
        "public, max-age=31536000, immutable" if filename.startswith("assets/") else "public, max-age=86400"
    )
    if mimetype.startswith("image/"):
        # Flutterwave's checkout shows our logo, loading it from their domain.
        response.headers["Access-Control-Allow-Origin"] = "*"
    return response


def _refuse(status: int, message: str):
    return jsonify({"ok": False, "error": message}), status


@bp.route("/naija-quiz/verify-payment", methods=["POST"])
@csrf.exempt  # no login or cookie involved; Flutterwave's answer is what counts
@limiter.limit("120 per hour")
def verify_payment():
    """
    Ask Flutterwave whether a payment is real before the game grants a Pass.

    Nothing the browser says about price or status is trusted: the plan comes
    from our own reference, and its price from passes.json.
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

    try:
        reply = requests.get(
            FLUTTERWAVE_VERIFY_URL.format(id=transaction_id),
            headers={"Authorization": f"Bearer {secret}", "Accept": "application/json"},
            timeout=(5, 15),
        )
    except requests.RequestException:
        current_app.logger.warning("Flutterwave could not be reached to verify %s", tx_ref)
        return _refuse(502, "Couldn't reach Flutterwave. Please try again.")

    if not _is_paid(reply, tx_ref, plan["amount"], passes["currency"]):
        current_app.logger.warning("payment %s not confirmed (HTTP %s)", tx_ref, reply.status_code)
        return _refuse(402, "This payment could not be confirmed.")
    return jsonify({"ok": True, "plan": match.group(1), "days": plan["days"]})


def _is_paid(reply, tx_ref: str, price: int, currency: str) -> bool:
    """Flutterwave's checklist: our reference, successful, right currency, enough money."""
    try:
        answer = reply.json()
        payment = answer["data"]
        return (
            reply.ok
            and answer["status"] == "success"
            and payment["status"] == "successful"
            and payment["tx_ref"] == tx_ref
            and payment["currency"] == currency
            and float(payment["amount"]) >= price
        )
    except (ValueError, KeyError, TypeError):
        return False
