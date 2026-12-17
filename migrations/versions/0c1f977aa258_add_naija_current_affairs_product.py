"""add the Naija Current Affairs product page

Content, not schema: inserts one published product at
/products/naija-current-affairs, with its waitlist open until the app is
live. It only inserts when no product has that slug, so it never overwrites
a row edited in the admin, and running it twice does nothing.

Once the app is live, open the product in the admin, turn the waitlist off
and set the button to the app's address (cta_label / cta_url).

The image ships in the repo (app/static/images/products/), not in uploads,
because the uploads folder is a server volume that the repo doesn't reach.

Revision ID: 0c1f977aa258
Revises: d7a2c4e8b915
Create Date: 2026-12-17

"""
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa


revision = '0c1f977aa258'
down_revision = 'd7a2c4e8b915'
branch_labels = None
depends_on = None


SLUG = 'naija-current-affairs'

DESCRIPTION = """\
Naija Current Affairs turns the general knowledge section of Nigerian exams into a few minutes of play a day. It's built for candidates preparing for **Army, Navy, Air Force and NDA recruitment**, **Police and paramilitary** screening, **Civil Service** exams and **Post-UTME**.

## How it works

- **Daily challenge.** Ten questions, fifteen seconds each, and the same set for everyone that day. Keep a streak going and share your score on WhatsApp.
- **Practice by topic.** Fourteen topics, from government and office holders to geography, the economy and recent events. Every answer comes with a short explanation.
- **Mock exams.** Timed papers shaped like the real ones, with presets for each exam and a score for every topic at the end.
- **Duels.** Seven questions head to head. A fast correct answer scores more. Send a friend the same questions and compare.
- **Smart review.** Questions you get wrong come back until you get them right.

## Questions you can trust

Every question is written in our own words and checked against an official source before it goes live. Facts that change, like office holders and governors, are flagged and reviewed regularly, and players can report a question that looks wrong.

## Free to start

The daily challenge, three topics, one mock exam and three duels a day are free. A Pass unlocks every topic, unlimited mocks and duels, from ₦500 a week.

Join the waitlist and we'll email you when it opens.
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
        'title': 'Naija Current Affairs',
        'slug': SLUG,
        'short_description': (
            'A daily current affairs game for Nigerian recruitment, Post-UTME and '
            'civil service exams: ten questions a day, timed mock exams and duels.'
        ),
        'description': DESCRIPTION,
        'image': '/static/images/products/naija-current-affairs.jpg',
        'published': True,
        'waitlist_enabled': True,
        'featured': False,
        'display_order': 0,
        'meta_title': 'Naija Current Affairs: daily practice for Nigerian exams',
        'meta_description': (
            'Ten current affairs questions a day, timed mock exams and duels for '
            'Army, Police, Civil Service and Post-UTME candidates. Join the waitlist.'
        ),
        'created_at': now,
        'updated_at': now,
    }])


def downgrade():
    # Removes the page only if it is still the one this migration created
    # (no waitlist sign-ups yet), so a downgrade never deletes real sign-ups.
    op.execute(sa.text(
        "DELETE FROM products WHERE slug = :slug "
        "AND NOT EXISTS (SELECT 1 FROM waitlist_subscribers w WHERE w.product_id = products.id)"
    ).bindparams(slug=SLUG))
