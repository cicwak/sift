FREE_DELIVERY_FROM = 3000
CITY_FEE = 350


def delivery_fee(subtotal: int) -> int:
    if subtotal >= FREE_DELIVERY_FROM:
        return 0
    return CITY_FEE
