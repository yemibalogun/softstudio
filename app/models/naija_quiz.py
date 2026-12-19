from app.extensions import db
from app.models import TimestampMixin


class NaijaQuizPayment(db.Model, TimestampMixin):
    """
    A Flutterwave payment that has unlocked a Naija Current Affairs Pass.

    Kept so one payment can unlock only one Pass: without it, anyone holding a
    paid transaction's ID and reference could have it confirmed again and
    again. Holds the payment's references, amount and plan only; no name,
    email or card details.
    """

    __tablename__ = "naija_quiz_payments"

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.String(20), unique=True, nullable=False)  # Flutterwave's ID
    tx_ref = db.Column(db.String(64), nullable=False)                       # the game's reference
    plan = db.Column(db.String(20), nullable=False)
    days = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)                    # what Flutterwave says was paid
    currency = db.Column(db.String(3), nullable=False)
