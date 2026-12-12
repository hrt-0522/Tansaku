from fastapi import Depends, FastAPI

from .db import get_db
from .routers import items
from .services.orders import OrderService

app = FastAPI()
app.include_router(items.router)


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/orders")
def create_order(payload: dict, db=Depends(get_db)):
    svc = OrderService(db)
    return svc.place(payload)
