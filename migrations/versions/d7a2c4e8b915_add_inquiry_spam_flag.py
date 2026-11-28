"""add spam flag to project inquiries

Additive only: a boolean with a server default (existing rows become not
spam) and a nullable reason. Safe to run against the production database.

Revision ID: d7a2c4e8b915
Revises: c5f1e9b3a7d2
Create Date: 2026-11-28

"""
from alembic import op
import sqlalchemy as sa


revision = 'd7a2c4e8b915'
down_revision = 'c5f1e9b3a7d2'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('project_inquiries',
                  sa.Column('is_spam', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('project_inquiries', sa.Column('spam_reason', sa.String(length=80), nullable=True))
    op.create_index(op.f('ix_project_inquiries_is_spam'), 'project_inquiries', ['is_spam'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_project_inquiries_is_spam'), table_name='project_inquiries')
    op.drop_column('project_inquiries', 'spam_reason')
    op.drop_column('project_inquiries', 'is_spam')
