from fastapi import APIRouter

from ..services import items as item_service

router = APIRouter(prefix="/items")


@router.get("/{item_id}")
async def read_item(item_id: int):
    return item_service.find(item_id)
