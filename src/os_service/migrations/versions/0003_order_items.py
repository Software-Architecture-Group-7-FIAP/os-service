"""servicos e pecas pedidos na abertura da OS

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08 11:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = ("service_ids", "products")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column(
            "service_orders", sa.Column(name, sa.JSON(), server_default="[]", nullable=False)
        )


def downgrade() -> None:
    for name in COLUMNS:
        op.drop_column("service_orders", name)
