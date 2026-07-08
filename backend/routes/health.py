"""Health / root endpoint."""
from fastapi import APIRouter


router = APIRouter(tags=["health"])


@router.get("/")
async def root():
    return {"service": "Enrollment Recovery Platform", "status": "ok"}
