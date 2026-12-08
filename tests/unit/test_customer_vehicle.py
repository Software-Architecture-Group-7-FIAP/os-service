import pytest

from os_service.domain.customer import Customer
from os_service.domain.enums import CustomerStatus
from os_service.domain.exceptions import ValidationError
from os_service.domain.vehicle import Vehicle

CPF = "52998224725"
OTHER_CPF = "11144477735"
CNPJ = "11222333000181"


def _customer() -> Customer:
    return Customer.create("Ana", CPF, "ana@example.com", "Rua A, 1")


def test_create_customer_normalizes_document() -> None:
    customer = Customer.create("Ana", "529.982.247-25", "ana@example.com", " Rua A ")
    assert customer.documents == (CPF,)
    assert customer.address == "Rua A"
    assert customer.is_active


def test_add_document_returns_new_instance() -> None:
    customer = _customer()
    updated = customer.add_document(CNPJ)
    assert updated.documents == (CPF, CNPJ)
    assert customer.documents == (CPF,)
    assert updated.has_document("11.222.333/0001-81")


def test_add_document_rules() -> None:
    with pytest.raises(ValidationError, match="Documento já cadastrado"):
        _customer().add_document(CPF)
    with pytest.raises(ValidationError, match="CPF já cadastrado"):
        _customer().add_document(OTHER_CPF)


def test_update_contact_and_status() -> None:
    updated = _customer().update_contact(name="Ana B", phone="11999990000", address="Rua B")
    assert (updated.name, updated.phone, updated.address, updated.email) == (
        "Ana B",
        "11999990000",
        "Rua B",
        "ana@example.com",
    )
    with pytest.raises(ValidationError):
        _customer().update_contact(address="  ")
    assert not _customer().change_status(CustomerStatus.INACTIVE).is_active


def test_vehicle_create_and_update() -> None:
    vehicle = Vehicle.create(1, "abc1d23", "sp", "São Paulo", "Prata", "VW", "Gol", 2020)
    assert (vehicle.plate, vehicle.state) == ("ABC1D23", "SP")
    updated = vehicle.update_details(color="Preto", year=2021)
    assert (updated.color, updated.year, vehicle.color) == ("Preto", 2021, "Prata")
    assert updated.update_details() == updated
    with pytest.raises(ValidationError, match="Ano"):
        vehicle.update_details(year=1800)
    with pytest.raises(ValidationError, match="Cidade"):
        Vehicle.create(1, "ABC1234", "SP", " ", "Prata", "VW", "Gol", 2020)
