import re

from validate_docbr import CNPJ, CPF

from os_service.domain.exceptions import ValidationError

_LEGACY_PLATE = re.compile(r"^[A-Z]{3}[0-9]{4}$")
_MERCOSUL_PLATE = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")
_STATES = frozenset(
    "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
)


def normalize_document(raw: str) -> str:
    """CPF (11 digitos) ou CNPJ (14 digitos) validos, so digitos."""
    cleaned = re.sub(r"\D", "", raw)
    if len(cleaned) == 11:
        if not CPF().validate(cleaned):
            raise ValidationError("CPF inválido")
    elif len(cleaned) == 14:
        if not CNPJ().validate(cleaned):
            raise ValidationError("CNPJ inválido")
    else:
        raise ValidationError("Documento inválido")
    return cleaned


def is_cpf(document: str) -> bool:
    return len(document) == 11


def normalize_plate(raw: str) -> str:
    normalized = raw.upper().replace("-", "").replace(" ", "")
    if _LEGACY_PLATE.match(normalized) or _MERCOSUL_PLATE.match(normalized):
        return normalized
    raise ValidationError("Placa inválida")


def normalize_state(raw: str) -> str:
    normalized = raw.strip().upper()
    if normalized not in _STATES:
        raise ValidationError("UF inválida")
    return normalized


def required_text(value: str, message: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(message)
    return cleaned
