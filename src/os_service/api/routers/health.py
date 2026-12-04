from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])


# Probes nao tocam o banco: assim o Aurora pode pausar quando nao ha trafego real.
@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
def readiness() -> dict[str, str]:
    return {"status": "ok"}
