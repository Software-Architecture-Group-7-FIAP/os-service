from typing import Any

from fastapi.testclient import TestClient

CPF = "52998224725"
CNPJ = "11222333000181"
OTHER_CPF = "11144477735"


def _customer(client: TestClient, auth: dict[str, str], document: str = CPF) -> dict[str, Any]:
    response = client.post(
        "/customers",
        json={"name": "Ana", "document": document, "email": "ana@example.com", "address": "Rua A"},
        headers=auth,
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _vehicle(
    client: TestClient, auth: dict[str, str], customer_id: int, plate: str = "ABC1D23"
) -> dict[str, Any]:
    response = client.post(
        "/vehicles",
        json={
            "customer_id": customer_id,
            "plate": plate,
            "state": "SP",
            "city": "São Paulo",
            "color": "Prata",
            "brand": "VW",
            "model": "Gol",
            "year": 2020,
        },
        headers=auth,
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_customer_crud(client: TestClient, auth: dict[str, str]) -> None:
    created = _customer(client, auth)
    cid = created["id"]
    assert created["documents"] == [CPF]
    assert client.get(f"/customers/{cid}", headers=auth).json()["name"] == "Ana"
    assert len(client.get("/customers", headers=auth).json()) == 1

    updated = client.put(f"/customers/{cid}", json={"phone": "11999990000"}, headers=auth)
    assert updated.json()["phone"] == "11999990000"

    with_cnpj = client.post(f"/customers/{cid}/documents", json={"document": CNPJ}, headers=auth)
    assert with_cnpj.json()["documents"] == [CPF, CNPJ]

    found = client.post("/customers/by-document", json={"document": CNPJ}, headers=auth)
    assert found.json()["id"] == cid

    inactive = client.patch(f"/customers/{cid}/status", json={"status": "Inativo"}, headers=auth)
    assert inactive.status_code == 200, inactive.text

    assert client.delete(f"/customers/{cid}", headers=auth).status_code == 204
    assert client.get(f"/customers/{cid}", headers=auth).status_code == 404


def test_customer_errors(client: TestClient, auth: dict[str, str]) -> None:
    _customer(client, auth)
    duplicate = client.post(
        "/customers",
        json={"name": "B", "document": CPF, "email": "b@example.com", "address": "Rua B"},
        headers=auth,
    )
    assert duplicate.status_code == 409
    first = client.post("/customers/by-document", json={"document": CPF}, headers=auth).json()
    client.post(f"/customers/{first['id']}/documents", json={"document": CNPJ}, headers=auth)
    other = _customer(client, auth, OTHER_CPF)
    taken = client.post(
        f"/customers/{other['id']}/documents", json={"document": CNPJ}, headers=auth
    )
    assert taken.status_code == 409
    invalid = client.post(
        "/customers",
        json={"name": "C", "document": "11111111111", "email": "c@example.com", "address": "R"},
        headers=auth,
    )
    assert invalid.status_code == 422
    missing = client.post(
        "/customers/by-document", json={"document": "11444777000161"}, headers=auth
    )
    assert missing.status_code == 404


def test_vehicle_crud(client: TestClient, auth: dict[str, str]) -> None:
    customer = _customer(client, auth)
    vehicle = _vehicle(client, auth, customer["id"], "abc-1234")
    vid = vehicle["id"]
    assert vehicle["plate"] == "ABC1234"
    assert client.get(f"/vehicles/{vid}", headers=auth).json()["model"] == "Gol"
    listed = client.get("/vehicles", params={"customer_id": customer["id"]}, headers=auth)
    assert [v["id"] for v in listed.json()] == [vid]
    owned = client.get(f"/customers/{customer['id']}/vehicles", headers=auth)
    assert [v["id"] for v in owned.json()] == [vid]

    updated = client.put(f"/vehicles/{vid}", json={"color": "Preto"}, headers=auth)
    assert updated.json()["color"] == "Preto"

    blocked = client.delete(f"/customers/{customer['id']}", headers=auth)
    assert blocked.status_code == 409

    assert client.delete(f"/vehicles/{vid}", headers=auth).status_code == 204
    assert client.get(f"/vehicles/{vid}", headers=auth).status_code == 404


def test_vehicle_errors(client: TestClient, auth: dict[str, str]) -> None:
    customer = _customer(client, auth)
    _vehicle(client, auth, customer["id"])
    duplicate = client.post(
        "/vehicles",
        json={
            "customer_id": customer["id"],
            "plate": "ABC1D23",
            "state": "SP",
            "city": "SP",
            "color": "Azul",
            "brand": "Fiat",
            "model": "Uno",
            "year": 2010,
        },
        headers=auth,
    )
    assert duplicate.status_code == 409
    no_owner = client.post(
        "/vehicles",
        json={
            "customer_id": 999,
            "plate": "XYZ9876",
            "state": "SP",
            "city": "SP",
            "color": "Azul",
            "brand": "Fiat",
            "model": "Uno",
            "year": 2010,
        },
        headers=auth,
    )
    assert no_owner.status_code == 404
    assert client.get("/customers/999/vehicles", headers=auth).status_code == 404
