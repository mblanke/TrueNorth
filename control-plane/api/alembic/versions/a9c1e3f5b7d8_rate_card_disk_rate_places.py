# Author: Marc-Andre Blanke
# Created: 2026-11-28T23:40:00Z
"""rate card disk rate: ten decimal places

Revision ID: a9c1e3f5b7d8
Revises: f8b0d2c4e6a7
Create Date: 2026-11-28 23:40:00.000000

Usage review (#556). ``rate_cards.per_gb_disk_hour`` goes from NUMERIC(14, 6) to
NUMERIC(18, 10). The page takes the disk rate per GB-month and stores it per GB-hour
(/730); at six places 0.02 a GB-month was stored 1.5% low and 0.0003 became 0. Stored
values keep their figure: widening the scale changes no number. Downgrade rounds back to
six places.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c1e3f5b7d8"
down_revision: str | None = "f8b0d2c4e6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD, NEW = sa.Numeric(14, 6), sa.Numeric(18, 10)


def _scale() -> int | None:
    cols = {c["name"]: c for c in sa.inspect(op.get_bind()).get_columns("rate_cards")}
    return getattr(cols["per_gb_disk_hour"]["type"], "scale", None)


def _retype(to: sa.Numeric, was: sa.Numeric) -> None:
    if _scale() == to.scale:
        return
    # Batch mode: SQLite cannot change a column's type in place.
    with op.batch_alter_table("rate_cards") as batch:
        batch.alter_column("per_gb_disk_hour", type_=to, existing_type=was, existing_nullable=False)


def upgrade() -> None:
    _retype(NEW, OLD)


def downgrade() -> None:
    _retype(OLD, NEW)
