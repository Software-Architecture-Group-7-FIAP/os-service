from fastapi.testclient import TestClient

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
