from fastapi import APIRouter
from fastapi.responses import JSONResponse

from rca.api.deps import RuntimeDep
from rca.api.schemas import Ready

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", response_model=Ready, responses={503: {"model": Ready}})
async def ready(runtime: RuntimeDep) -> JSONResponse:
    # without the twin there is no bus to wait for
    bus = runtime.consumer.connected if runtime.consumer is not None else True
    body = Ready(db=await runtime.db_ready(), bus=bus)
    return JSONResponse(body.model_dump(), status_code=200 if body.db and body.bus else 503)
