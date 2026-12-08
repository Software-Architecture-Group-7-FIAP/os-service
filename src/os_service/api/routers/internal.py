"""API interna (chamada pela lambda-auth). Protegida por token compartilhado em header."""

from fastapi import APIRouter, Depends

from os_service.api.deps import Customers, require_internal_token
from os_service.api.schemas import DocumentIn, InternalCustomerOut

router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_token)]
)


@router.post("/customers/lookup", response_model=InternalCustomerOut)
def lookup_customer(body: DocumentIn, service: Customers) -> InternalCustomerOut:
    return InternalCustomerOut.model_validate(service.get_by_document(body.document))
