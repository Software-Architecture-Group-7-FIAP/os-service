"""Cotacao sincrona no execution-service: item inexistente vira erro na hora para o admin."""

from collections.abc import Callable, Sequence
from dataclasses import asdict

import httpx
from pydantic import BaseModel

from os_service.application.ports import Quote, QuoteLine
from os_service.domain.exceptions import NotFoundError, UpstreamError, ValidationError
from os_service.domain.saga import ProductLine

TIMEOUT_SECONDS = 5


class _Line(BaseModel):
    kind: str
    item_id: str
    name: str
    quantity: int
    unit_price: str


class _Part(BaseModel):
    product_id: str
    quantity: int


class _Quote(BaseModel):
    lines: list[_Line]
    parts: list[_Part]
    total: str


class ExecutionClient:
    def __init__(
        self,
        base_url: str,
        token: Callable[[], str],
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._token = token
        self._client = httpx.Client(base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport)

    def quote(self, service_ids: Sequence[str], products: Sequence[ProductLine]) -> Quote:
        body = {"service_ids": list(service_ids), "products": [asdict(p) for p in products]}
        headers = {"X-Internal-Token": self._token()}
        try:
            response = self._client.post("/internal/quote", json=body, headers=headers)
        except httpx.HTTPError as error:
            raise UpstreamError("execution-service indisponível") from error
        if response.status_code == 404:
            raise NotFoundError(str(response.json()["detail"]))
        if response.status_code == 422:
            raise ValidationError(str(response.json()["detail"]))
        if response.is_error:
            raise UpstreamError(f"execution-service respondeu {response.status_code}")
        quote = _Quote.model_validate_json(response.content)
        return Quote(
            lines=tuple(QuoteLine(**line.model_dump()) for line in quote.lines),
            parts=tuple(ProductLine(**part.model_dump()) for part in quote.parts),
            total=quote.total,
        )
