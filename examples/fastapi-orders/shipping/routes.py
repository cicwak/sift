from fastapi import APIRouter, Query

from .rates import delivery_fee

router = APIRouter(prefix="/shipping")


@router.get("/quote")
def shipping_quote(subtotal: int = Query(ge=0)):
    return {"delivery": delivery_fee(subtotal)}


@router.get("/pickup-points")
def pickup_points():
    return {"points": ["Москва, Тверская, 7", "Москва, Арбат, 12"]}
