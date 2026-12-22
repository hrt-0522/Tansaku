from fastapi import APIRouter

router = APIRouter()

@router.get("/records")
def browse(): pass

@router.patch("/records")
def modify(): pass

@router.get("/audit", name="audit_log")
def history(): pass
