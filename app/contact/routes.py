import bleach
from flask import Blueprint, flash, render_template, redirect, url_for, request
from flask_wtf.csrf import CSRFError

from app.extensions import db, limiter
from app.contact.forms import ProjectInquiryForm
from app.contact.spam import render_token, seconds_since_render, spam_reason
from app.models import ProjectInquiry
from app import emails

bp = Blueprint("contact", __name__)


def _clean(text: str | None) -> str | None:
    """Strip any HTML from free-text fields before storage/display."""
    if text is None:
        return None
    return bleach.clean(text, tags=[], strip=True)


@bp.route("/", methods=["GET", "POST"])
# Sending only: limiting the page itself locked out real visitors who simply
# reloaded it while a bot was hammering the form.
@limiter.limit("5 per hour", methods=["POST"])
def index():
    form = ProjectInquiryForm()
    if request.method == "GET":
        # Stamped when the page is shown, never on a submission: a bot that
        # leaves the field out must not be handed a fresh one.
        form.rendered_at.data = render_token()

    if form.validate_on_submit():
        if form.website.data:
            # Honeypot tripped — silently pretend success, don't persist.
            return redirect(url_for("contact.success"))

        inquiry = ProjectInquiry()
        inquiry.name = _clean(form.name.data)
        inquiry.email = (form.email.data or "").strip().lower()
        inquiry.company = _clean(form.company.data)
        inquiry.phone = _clean(form.phone.data)
        inquiry.project_type = form.project_type.data
        inquiry.project_description = _clean(form.project_description.data)
        inquiry.current_process = _clean(form.current_process.data)
        inquiry.desired_outcome = _clean(form.desired_outcome.data)
        inquiry.budget_range = _clean(form.budget_range.data)
        inquiry.timeline = _clean(form.timeline.data)
        inquiry.referral_source = _clean(form.referral_source.data)
        # request.remote_addr is now the real client IP - ProxyFix (app/__init__.py)
        # parses the trusted X-Forwarded-For hop instead of us reading the raw header.
        inquiry.ip_address = request.remote_addr
        inquiry.user_agent = request.headers.get("User-Agent", "")[:255]

        inquiry.spam_reason = spam_reason(
            inquiry.project_description,
            " ".join(filter(None, [inquiry.current_process, inquiry.desired_outcome, inquiry.company])),
            seconds_since_render(form.rendered_at.data),
        )
        inquiry.is_spam = inquiry.spam_reason is not None

        db.session.add(inquiry)
        db.session.commit()

        # Spam gets the same "thanks" page - telling a bot it was caught only
        # teaches it - but no email: not to us, and not to the address it
        # typed, which is usually a real stranger's.
        if not inquiry.is_spam:
            emails.send_inquiry_admin_notification(inquiry)
            emails.send_inquiry_confirmation(inquiry)

        return redirect(url_for("contact.success"))

    return render_template("contact/index.html", form=form)


@bp.errorhandler(CSRFError)
def expired_form(err):
    """
    The form's security token did not check out - usually a session that
    lapsed while someone was writing a long brief, or a browser that dropped
    the cookie. A bare "Bad request" page would throw their text away, so
    show the form again, filled in as they left it, with a fresh token.
    Nothing is saved or sent: they only have to press Send again.
    """
    from app import _record_error_event
    _record_error_event(400, err)
    # Keeps what they typed, render stamp included, so the spam filter's
    # timing check still measures from when they first opened the page.
    form = ProjectInquiryForm(formdata=request.form)
    flash("Your session expired before the form was sent. Everything you wrote is "
          "still here - please press Send again.", "warning")
    return render_template("contact/index.html", form=form), 400


@bp.route("/success")
def success():
    return render_template("contact/success.html")
