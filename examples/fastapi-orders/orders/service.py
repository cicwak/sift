from enum import Enum


class OrderStatus(str, Enum):
    CREATED = "created"
    SHIPPED = "shipped"
    DELIVERED = "delivered"


class OrderService:
    def __init__(self, warehouse: str):
        self.warehouse = warehouse

    def describe(self, order_id: int) -> dict:
        return {
            "id": order_id,
            "warehouse": self.warehouse,
            "status": OrderStatus.SHIPPED,
        }

    def list_warehouses(self) -> list[str]:
        return [self.warehouse]
