"""Add editable race articles.

Revision ID: 20261202_0033
Revises: 20261017_0032
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261202_0033"
down_revision = "20261017_0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "race_articles",
        sa.Column("slug", sa.String(length=120), primary_key=True),
        sa.Column("race_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("content", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
    )
    op.create_index(
        "ix_race_articles_order",
        "race_articles",
        [sa.text("race_date DESC"), "start_time", "slug"],
    )


def downgrade() -> None:
    op.drop_table("race_articles")
