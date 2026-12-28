"""add the Academy Medical Records product page

Content, not schema: inserts one published product at
/products/academy-medical-records, with its waitlist open and a button to
the contact form for demos. It only inserts when no product has that slug,
so it never overwrites a row edited in the admin, and running it twice does
nothing.

The page names no client on purpose. Keep it that way: which institution
runs a medical system is not ours to publish.

The image ships in the repo (app/static/images/products/), not in uploads,
because the uploads folder is a server volume that the repo doesn't reach.
The people in it are made up.

Revision ID: 5b8e1d7c3f42
Revises: a6d3f0b2c918
Create Date: 2026-12-28

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = '5b8e1d7c3f42'
down_revision = 'a6d3f0b2c918'
branch_labels = None
depends_on = None


SLUG = 'academy-medical-records'

DESCRIPTION = """\
Academy Medical Records replaces the paper files and spreadsheets in a training academy's clinic. Each trainee has one medical history, and every member of staff sees the part of it their job needs.

## From check-in to pharmacy

- **Front desk.** Check a trainee in by number and choose a doctor. The doctor's waiting list updates straight away.
- **Doctor.** Open the full history, then record the examination, diagnosis, plan, prescription and any excuse from duty.
- **Pharmacy.** See the prescriptions waiting to be dispensed, exactly as the doctor wrote them.
- **Nurse.** Admit one trainee or several at once, by name or number.

## For the people in charge of training

- **Who is unwell today.** Admitted trainees and the day's sick reports on one page, with sick reports charted by month.
- **Days lost.** Days admitted and days confined are counted for each training year, and a trainee who has missed too many is flagged for a medical board.

## Private by design

- **Access by role.** Six staff roles, each limited to its own pages. Only doctors can open the medical notes.
- **An access log.** It records who opened or changed a trainee's record, and when.
- **Protected logins.** Repeated wrong passwords lock the login for 15 minutes.

It works in the browser on a computer, tablet or phone.

We set it up for each academy, with its own courses, units and departments. Ask for a demo, or join the waitlist and we'll email you when it opens.
"""


products = sa.table(
    'products',
    sa.column('title', sa.String),
    sa.column('slug', sa.String),
    sa.column('short_description', sa.String),
    sa.column('description', sa.Text),
    sa.column('image', sa.String),
    sa.column('published', sa.Boolean),
    sa.column('waitlist_enabled', sa.Boolean),
    sa.column('featured', sa.Boolean),
    sa.column('display_order', sa.Integer),
    sa.column('cta_label', sa.String),
    sa.column('cta_url', sa.String),
    sa.column('meta_title', sa.String),
    sa.column('meta_description', sa.String),
    sa.column('created_at', sa.DateTime(timezone=True)),
    sa.column('updated_at', sa.DateTime(timezone=True)),
)


def upgrade():
    bind = op.get_bind()
    exists = bind.execute(
        sa.text('SELECT 1 FROM products WHERE slug = :slug'), {'slug': SLUG}
    ).first()
    if exists:
        return

    now = datetime.now(timezone.utc)
    op.bulk_insert(products, [{
        'title': 'Academy Medical Records',
        'slug': SLUG,
        'short_description': (
            "Medical records for a training academy's clinic: check-in, "
            'consultations, prescriptions and admissions in one place, with each '
            'member of staff seeing only what their job needs.'
        ),
        'description': DESCRIPTION,
        'image': '/static/images/products/academy-medical-records.jpg',
        'published': True,
        'waitlist_enabled': True,
        'featured': False,
        'display_order': 0,
        'cta_label': 'Ask for a demo',
        'cta_url': '/contact/',
        'meta_title': 'Academy Medical Records: clinic software for academies',
        'meta_description': (
            "Check-in, consultations, prescriptions and admissions for a training "
            "academy's clinic, with access by role and a log of who opened what."
        ),
        'created_at': now,
        'updated_at': now,
    }])


def downgrade():
    # Removes the page only if it has no waitlist sign-ups yet, so a downgrade
    # never deletes real sign-ups.
    op.execute(sa.text(
        "DELETE FROM products WHERE slug = :slug "
        "AND NOT EXISTS (SELECT 1 FROM waitlist_subscribers w WHERE w.product_id = products.id)"
    ).bindparams(slug=SLUG))
