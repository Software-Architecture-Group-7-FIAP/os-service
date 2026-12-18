from alembic import command
from sqlalchemy import Engine, inspect

from os_service.migrate import _alembic_config, upgrade

ADDED = {"service_ids", "products"}
ACTIVE_VEHICLE_INDEX = "uq_service_orders_active_vehicle"


def _order_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("service_orders")}


def test_should_undo_and_redo_the_order_items_migration(engine: Engine) -> None:
    assert ADDED <= _order_columns(engine)

    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "0002")
    assert not ADDED & _order_columns(engine)

    upgrade(engine)
    assert ADDED <= _order_columns(engine)


def _order_indexes(engine: Engine) -> set[str]:
    return {index["name"] for index in inspect(engine).get_indexes("service_orders")}


def test_should_undo_and_redo_the_active_vehicle_index(engine: Engine) -> None:
    assert ACTIVE_VEHICLE_INDEX in _order_indexes(engine)

    with engine.begin() as connection:
        command.downgrade(_alembic_config(connection), "0003")
    assert ACTIVE_VEHICLE_INDEX not in _order_indexes(engine)

    upgrade(engine)
    assert ACTIVE_VEHICLE_INDEX in _order_indexes(engine)
