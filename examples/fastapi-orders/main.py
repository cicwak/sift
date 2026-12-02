from fastapi import FastAPI

from billing.routes import router as billing_router
from checkout.routes import router as checkout_router
from orders.routes import router as orders_router
from shipping.routes import router as shipping_router
from support.routes import router as support_router

app = FastAPI(title="Заказы")
app.include_router(orders_router, prefix="/api")
app.include_router(shipping_router, prefix="/api")
app.include_router(checkout_router, prefix="/api")
app.include_router(billing_router, prefix="/api")
app.include_router(support_router, prefix="/api")
