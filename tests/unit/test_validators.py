import pytest

from os_service.domain.exceptions import ValidationError
from os_service.domain.validators import (
    normalize_document,
    normalize_plate,
    normalize_state,
    required_text,
)


def test_document_accepts_formatted_cpf_and_cnpj() -> None:
    assert normalize_document("529.982.247-25") == "52998224725"
    assert normalize_document("11.222.333/0001-81") == "11222333000181"


@pytest.mark.parametrize(
    ("raw", "message"),
    [("11111111111", "CPF inválido"), ("11222333000100", "CNPJ inválido"), ("123", "Documento")],
)
def test_document_rejects_invalid(raw: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        normalize_document(raw)


def test_plate_accepts_legacy_and_mercosul() -> None:
    assert normalize_plate("abc-1234") == "ABC1234"
    assert normalize_plate("abc 1d23") == "ABC1D23"
    with pytest.raises(ValidationError):
        normalize_plate("AB12345")


def test_state_and_required_text() -> None:
    assert normalize_state(" sp ") == "SP"
    with pytest.raises(ValidationError):
        normalize_state("XX")
    with pytest.raises(ValidationError, match="obrigatório"):
        required_text("   ", "Campo obrigatório")
