from dataclasses import dataclass, replace
from datetime import datetime

from os_service.domain.exceptions import ValidationError
from os_service.domain.validators import normalize_plate, normalize_state, required_text

_MIN_YEAR = 1900
_MAX_YEAR = 2100


def _valid_year(year: int) -> int:
    if year < _MIN_YEAR or year > _MAX_YEAR:
        raise ValidationError("Ano do veículo inválido")
    return year


@dataclass(frozen=True)
class Vehicle:
    id: int | None
    customer_id: int
    plate: str
    state: str
    city: str
    color: str
    brand: str
    model: str
    year: int
    created_at: datetime | None = None

    @classmethod
    def create(
        cls,
        customer_id: int,
        plate: str,
        state: str,
        city: str,
        color: str,
        brand: str,
        model: str,
        year: int,
    ) -> "Vehicle":
        return cls(
            id=None,
            customer_id=customer_id,
            plate=normalize_plate(plate),
            state=normalize_state(state),
            city=required_text(city, "Cidade do veículo é obrigatória"),
            color=required_text(color, "Cor do veículo é obrigatória"),
            brand=required_text(brand, "Marca do veículo é obrigatória"),
            model=required_text(model, "Modelo do veículo é obrigatório"),
            year=_valid_year(year),
        )

    def update_details(
        self,
        state: str | None = None,
        city: str | None = None,
        color: str | None = None,
        brand: str | None = None,
        model: str | None = None,
        year: int | None = None,
    ) -> "Vehicle":
        def text(value: str | None, current: str, message: str) -> str:
            return current if value is None else required_text(value, message)

        return replace(
            self,
            state=self.state if state is None else normalize_state(state),
            city=text(city, self.city, "Cidade do veículo é obrigatória"),
            color=text(color, self.color, "Cor do veículo é obrigatória"),
            brand=text(brand, self.brand, "Marca do veículo é obrigatória"),
            model=text(model, self.model, "Modelo do veículo é obrigatório"),
            year=self.year if year is None else _valid_year(year),
        )
