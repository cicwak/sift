from rates import Delivery, format_receipt, shipping_fee


def checkout(subtotal: int) -> int:
    fee = shipping_fee(subtotal, Delivery.COURIER)
    return subtotal + fee


if __name__ == "__main__":
    print(format_receipt(checkout(1800)))
