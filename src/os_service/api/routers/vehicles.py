from fastapi import APIRouter, Query, status

from os_service.api.deps import CurrentUser, Vehicles
from os_service.api.schemas import VehicleCreate, VehicleOut, VehicleUpdate

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.post("", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def create(body: VehicleCreate, service: Vehicles, _: CurrentUser) -> VehicleOut:
    vehicle = service.create(
        body.customer_id,
        body.plate,
        body.state,
        body.city,
        body.color,
        body.brand,
        body.model,
        body.year,
    )
    return VehicleOut.model_validate(vehicle)


@router.get("", response_model=list[VehicleOut])
def list_vehicles(
    service: Vehicles,
    _: CurrentUser,
    customer_id: int | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> list[VehicleOut]:
    return [VehicleOut.model_validate(v) for v in service.list(customer_id, skip, limit)]


@router.get("/{vehicle_id}", response_model=VehicleOut)
def get(vehicle_id: int, service: Vehicles, _: CurrentUser) -> VehicleOut:
    return VehicleOut.model_validate(service.get(vehicle_id))


@router.put("/{vehicle_id}", response_model=VehicleOut)
def update(vehicle_id: int, body: VehicleUpdate, service: Vehicles, _: CurrentUser) -> VehicleOut:
    vehicle = service.update(
        vehicle_id, body.state, body.city, body.color, body.brand, body.model, body.year
    )
    return VehicleOut.model_validate(vehicle)


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(vehicle_id: int, service: Vehicles, _: CurrentUser) -> None:
    service.delete(vehicle_id)
