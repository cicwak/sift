from fastapi import APIRouter

router = APIRouter(prefix="/support")


@router.get("/hours")
def support_hours():
    return {"opens": "09:00", "closes": "21:00", "timezone": "Europe/Moscow"}
