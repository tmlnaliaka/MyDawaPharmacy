from fastapi import APIRouter
from .endpoints import (
    auth,
    products,
    orders,
    prescriptions,
    pharmacist,
    inventory,
    cart,
    doctor,
    content,
    payments,
    hiv_tests,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(products.router, prefix="/products", tags=["products"])
api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
api_router.include_router(prescriptions.router, prefix="/prescriptions", tags=["prescriptions"])
api_router.include_router(pharmacist.router, prefix="/pharmacist", tags=["pharmacist"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["inventory"])
api_router.include_router(cart.router, prefix="/cart", tags=["cart"])
api_router.include_router(doctor.router, prefix="/doctor", tags=["doctor"])
api_router.include_router(content.router, prefix="/content", tags=["content"])
api_router.include_router(payments.router, prefix="/payments", tags=["payments"])
api_router.include_router(hiv_tests.router, prefix="/hiv-tests", tags=["hiv-tests"])
api_router.include_router(hiv_tests.router, prefix="/hiv-test", tags=["hiv-tests"], include_in_schema=False)
