from alembic import command
from sqlalchemy import Engine, inspect

from os_service.migrate import _alembic_config, upgrade

ADDED = {"service_ids", "products"}


def _order_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("service_orders")}


def test_should_undo_and_redo_the_order_items_migration(engine: Engine) -> None:
    assert ADDED <= _order_columns(engine)

    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "0002")
    assert not ADDED & _order_columns(engine)

    upgrade(engine)
    assert ADDED <= _order_columns(engine)
