from typing import Annotated

from fastapi import APIRouter, Depends

from .service import OrderService

router = APIRouter(prefix="/orders")


def default_warehouse() -> str:
    return "Москва"


def order_service(warehouse: Annotated[str, Depends(default_warehouse)]) -> OrderService:
    return OrderService(warehouse)


@router.get("/{order_id}")
def get_order(order_id: int, service: Annotated[OrderService, Depends(order_service)]):
    return service.describe(order_id)


@router.get("/locations/all")
def list_locations(service: Annotated[OrderService, Depends(order_service)]):
    return service.list_warehouses()
