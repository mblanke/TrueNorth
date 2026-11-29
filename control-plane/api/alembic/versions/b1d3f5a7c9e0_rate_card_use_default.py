# Author: Marc-Andre Blanke
# Created: 2026-11-29T04:30:00Z
"""rate card: return to the platform default

Revision ID: b1d3f5a7c9e0
Revises: a9c1e3f5b7d8
Create Date: 2026-11-29 04:30:00.000000

Usage review (#554). ``rate_cards.use_default``: a tenant's card that carries no rates of
its own; from its ``effective_from`` on the tenant pays the platform default again. It is
how a card is retired without editing or deleting one. Additive: every existing card gets
false. Downgrade drops the column (a tenant then pays such a card's zero rates: remove
those rows first if any exist).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1d3f5a7c9e0"
down_revision: str | None = "a9c1e3f5b7d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has() -> bool:
    return "use_default" in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("rate_cards")}


def upgrade() -> None:
    if _has():
        return
    op.add_column("rate_cards", sa.Column("use_default", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    if not _has():
        return
    # Batch mode: SQLite before 3.35 cannot drop a column in place.
    with op.batch_alter_table("rate_cards") as batch:
        batch.drop_column("use_default")
