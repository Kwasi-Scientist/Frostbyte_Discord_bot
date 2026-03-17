"""Initial application schema."""

from __future__ import annotations

from alembic import op

from app.db.base import Base
import app.db.models  # noqa: F401

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the initial application schema from the ORM metadata."""
    bind = op.get_bind()
    Base.metadata.create_all(bind)


def downgrade() -> None:
    """Drop the initial application schema."""
    bind = op.get_bind()
    Base.metadata.drop_all(bind)
