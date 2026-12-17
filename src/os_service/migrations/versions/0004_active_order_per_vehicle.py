"""no maximo uma OS ativa por veiculo

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-17 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTIVE_ORDER = sa.text("status <> 'Entregue'")


def upgrade() -> None:
    # Duas aberturas simultaneas passavam juntas pela checagem da aplicacao (READ COMMITTED).
    op.create_index(
        "uq_service_orders_active_vehicle",
        "service_orders",
        ["vehicle_id"],
        unique=True,
        postgresql_where=ACTIVE_ORDER,
        sqlite_where=ACTIVE_ORDER,
    )


def downgrade() -> None:
    op.drop_index("uq_service_orders_active_vehicle", table_name="service_orders")
