"""record Naija Current Affairs Pass payments, so each unlocks one Pass

Revision ID: a6d3f0b2c918
Revises: 0c1f977aa258
Create Date: 2026-12-19

"""
from alembic import op
import sqlalchemy as sa


revision = 'a6d3f0b2c918'
down_revision = '0c1f977aa258'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'naija_quiz_payments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('transaction_id', sa.String(length=20), nullable=False),
        sa.Column('tx_ref', sa.String(length=64), nullable=False),
        sa.Column('plan', sa.String(length=20), nullable=False),
        sa.Column('days', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('transaction_id'),
    )


def downgrade():
    op.drop_table('naija_quiz_payments')
