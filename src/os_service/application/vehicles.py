from os_service.application.ports import (
    CustomerRepository,
    ServiceOrderRepository,
    VehicleRepository,
)
from os_service.domain.exceptions import ConflictError, NotFoundError
from os_service.domain.vehicle import Vehicle


class VehicleService:
    def __init__(
        self,
        vehicles: VehicleRepository,
        customers: CustomerRepository,
        orders: ServiceOrderRepository,
    ) -> None:
        self._vehicles = vehicles
        self._customers = customers
        self._orders = orders

    def create(
        self,
        customer_id: int,
        plate: str,
        state: str,
        city: str,
        color: str,
        brand: str,
        model: str,
        year: int,
    ) -> Vehicle:
        if self._customers.get(customer_id) is None:
            raise NotFoundError("Cliente não encontrado")
        vehicle = Vehicle.create(customer_id, plate, state, city, color, brand, model, year)
        if self._vehicles.get_by_plate(vehicle.plate) is not None:
            raise ConflictError("Placa já cadastrada")
        return self._vehicles.add(vehicle)

    def get(self, vehicle_id: int) -> Vehicle:
        vehicle = self._vehicles.get(vehicle_id)
        if vehicle is None:
            raise NotFoundError("Veículo não encontrado")
        return vehicle

    def list(
        self, customer_id: int | None = None, skip: int = 0, limit: int = 100
    ) -> list[Vehicle]:
        return self._vehicles.list(customer_id, skip, limit)

    def update(
        self,
        vehicle_id: int,
        state: str | None = None,
        city: str | None = None,
        color: str | None = None,
        brand: str | None = None,
        model: str | None = None,
        year: int | None = None,
    ) -> Vehicle:
        updated = self.get(vehicle_id).update_details(state, city, color, brand, model, year)
        return self._vehicles.update(updated)

    def delete(self, vehicle_id: int) -> None:
        self.get(vehicle_id)
        if self._orders.has_active_for_vehicle(vehicle_id):
            raise ConflictError("Veículo possui ordem de serviço ativa")
        self._vehicles.delete(vehicle_id)
