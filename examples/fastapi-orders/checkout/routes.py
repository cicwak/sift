from fastapi import APIRouter, Query

from shipping.rates import delivery_fee

router = APIRouter(prefix="/checkout")


@router.get("/total")
def checkout_total(subtotal: int = Query(ge=0)):
    fee = delivery_fee(subtotal)
    return {"subtotal": subtotal, "delivery": fee, "total": subtotal + fee}
