from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from os_service.adapters.db.models import ServiceOrderModel
from os_service.adapters.db.repositories import SqlServiceOrderRepository
from os_service.domain.exceptions import NotFoundError
from os_service.domain.saga import ProductLine
from tests.api.test_customers_vehicles import OTHER_CPF, _customer, _vehicle


def _setup(client: TestClient, auth: dict[str, str]) -> tuple[int, int]:
    customer = _customer(client, auth)
    vehicle = _vehicle(client, auth, customer["id"])
    return customer["id"], vehicle["id"]


def _open(client: TestClient, auth: dict[str, str], cid: int, vid: int) -> int:
    response = client.post(
        "/service-orders", json={"customer_id": cid, "vehicle_id": vid}, headers=auth
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def test_open_and_manage_order(client: TestClient, auth: dict[str, str]) -> None:
    cid, vid = _setup(client, auth)
    oid = _open(client, auth, cid, vid)

    order = client.get(f"/service-orders/{oid}", headers=auth).json()
    assert order["status"] == "Recebida"
    assert order["history"][0]["actor"] == "admin"
    assert (order["service_ids"], order["products"]) == ([], [])

    assigned = client.patch(
        f"/service-orders/{oid}/assign-mechanic", json={"mechanic_name": "João"}, headers=auth
    ).json()
    assert assigned["status"] == "Em diagnóstico"
    assert assigned["mechanic_name"] == "João"

    urgent = client.patch(
        f"/service-orders/{oid}/priority", json={"priority": "Urgente"}, headers=auth
    )
    assert urgent.json()["priority"] == "Urgente", urgent.text

    reverted = client.patch(
        f"/service-orders/{oid}/status-override",
        json={"status": "Recebida", "reason": "erro de cadastro"},
        headers=auth,
    ).json()
    assert reverted["status"] == "Recebida"
    assert [h["transition_type"] for h in reverted["history"]][-1] == "break_glass_override"

    not_finished = client.post(f"/service-orders/{oid}/deliver", headers=auth)
    assert not_finished.status_code == 422


def test_open_with_services_and_parts_checks_the_catalog(
    client: TestClient, auth: dict[str, str]
) -> None:
    cid, vid = _setup(client, auth)
    items = {"service_ids": ["s1"], "products": [{"product_id": "p1", "quantity": 2}]}
    body = {"customer_id": cid, "vehicle_id": vid, **items}
    quotes = client.app.state.runtime.__dict__  # type: ignore[attr-defined]

    quotes["quotes"] = Mock(quote=Mock(side_effect=NotFoundError("Serviço não encontrado")))
    assert client.post("/service-orders", json=body, headers=auth).status_code == 404

    quotes["quotes"] = Mock()
    opened = client.post("/service-orders", json=body, headers=auth)
    assert opened.status_code == 201, opened.text
    order = client.get(f"/service-orders/{opened.json()['id']}", headers=auth).json()
    assert {key: order[key] for key in items} == items
    quotes["quotes"].quote.assert_called_once_with(["s1"], [ProductLine("p1", 2)])


def test_open_rules(client: TestClient, auth: dict[str, str]) -> None:
    cid, vid = _setup(client, auth)
    _open(client, auth, cid, vid)
    again = client.post(
        "/service-orders", json={"customer_id": cid, "vehicle_id": vid}, headers=auth
    )
    assert again.status_code == 409

    other = _customer(client, auth, OTHER_CPF)
    foreign = client.post(
        "/service-orders", json={"customer_id": other["id"], "vehicle_id": vid}, headers=auth
    )
    assert foreign.status_code == 404
    missing = client.post(
        "/service-orders", json={"customer_id": 999, "vehicle_id": vid}, headers=auth
    )
    assert missing.status_code == 404

    client.patch(f"/customers/{other['id']}/status", json={"status": "Inativo"}, headers=auth)
    other_vehicle = _vehicle(client, auth, other["id"], "XYZ9876")
    inactive = client.post(
        "/service-orders",
        json={"customer_id": other["id"], "vehicle_id": other_vehicle["id"]},
        headers=auth,
    )
    assert inactive.status_code == 422

    blocked = client.delete(f"/vehicles/{vid}", headers=auth)
    assert blocked.status_code == 409
    assert client.get("/service-orders/999", headers=auth).status_code == 404


def test_list_filters_and_pagination(client: TestClient, auth: dict[str, str]) -> None:
    cid, vid = _setup(client, auth)
    oid = _open(client, auth, cid, vid)
    page = client.get("/service-orders", headers=auth).json()
    assert (page["total"], page["items"][0]["id"]) == (1, oid)

    received = client.get("/service-orders", params={"status": "Recebida"}, headers=auth).json()
    assert received["total"] == 1
    diagnosis = client.get(
        "/service-orders", params={"status": "Em diagnóstico"}, headers=auth
    ).json()
    assert diagnosis["total"] == 0
    with_closed = client.get(
        "/service-orders", params={"include_closed": True, "page": 2, "page_size": 1}, headers=auth
    ).json()
    assert (with_closed["total"], with_closed["items"]) == (1, [])


def test_should_list_by_status_then_oldest_first(
    client: TestClient, auth: dict[str, str], engine: Engine
) -> None:
    customer = _customer(client, auth)
    statuses = [
        "Entregue",
        "Recebida",
        "Em diagnóstico",
        "Recebida",
        "Aguardando aprovação",
        "Aguardando compra",
        "Em execução",
        "Aguardando início",
        "Finalizada",
        "Em execução",
    ]
    for number, status in enumerate(statuses):
        vehicle = _vehicle(client, auth, customer["id"], plate=f"ABC1D{number:02}")
        oid = _open(client, auth, customer["id"], vehicle["id"])
        with engine.begin() as connection:
            change = update(ServiceOrderModel).where(ServiceOrderModel.id == oid)
            connection.execute(change.values(status=status))

    def listed(**params: object) -> list[tuple[str, int]]:
        items = client.get("/service-orders", params=params, headers=auth).json()["items"]
        return [(item["status"], item["id"]) for item in items]

    open_orders = [
        ("Em execução", 7),
        ("Em execução", 10),
        ("Aguardando início", 8),
        ("Aguardando compra", 6),
        ("Aguardando aprovação", 5),
        ("Em diagnóstico", 3),
        ("Recebida", 2),
        ("Recebida", 4),
    ]
    assert listed() == open_orders
    assert listed(include_closed=True) == [*open_orders, ("Finalizada", 9), ("Entregue", 1)]


def test_should_return_409_when_concurrent_open_passes_the_active_order_check(
    client: TestClient, auth: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    cid, vid = _setup(client, auth)
    _open(client, auth, cid, vid)
    # A segunda requisicao leu "nenhuma OS ativa" antes do commit da primeira.
    monkeypatch.setattr(SqlServiceOrderRepository, "has_active_for_vehicle", lambda *_: False)

    again = client.post(
        "/service-orders", json={"customer_id": cid, "vehicle_id": vid}, headers=auth
    )

    assert again.status_code == 409
    listed = client.get("/service-orders", params={"include_closed": True}, headers=auth).json()
    assert listed["total"] == 1
