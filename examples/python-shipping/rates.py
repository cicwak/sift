from enum import Enum


class Delivery(Enum):
    PICKUP = "pickup"
    COURIER = "courier"


FREE_FROM = 3000
COURIER_FEE = 350


def shipping_fee(subtotal: int, delivery: Delivery) -> int:
    if delivery is Delivery.PICKUP or subtotal >= FREE_FROM:
        return 0
    return COURIER_FEE


def format_receipt(total: int) -> str:
    return f"К оплате {total} ₽"
