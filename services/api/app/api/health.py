from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz(request: Request) -> JSONResponse:
    redis = getattr(request.app.state, "redis", None)
    redis_ok = False
    if redis is not None:
        try:
            redis_ok = bool(await redis.ping())
        except Exception:
            redis_ok = False

    session_factory = getattr(request.app.state, "db_session_factory", None)
    db_ok = True
    if session_factory is not None:
        db_ok = False
        try:
            async with session_factory() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False

    if not redis_ok or not db_ok:
        content = {"status": "degraded", "redis": "ok" if redis_ok else "unavailable"}
        if session_factory is not None:
            content["database"] = "ok" if db_ok else "unavailable"
        return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content=content)

    content = {"status": "ok", "redis": "ok"}
    if session_factory is not None:
        content["database"] = "ok"
    return JSONResponse(status_code=status.HTTP_200_OK, content=content)
