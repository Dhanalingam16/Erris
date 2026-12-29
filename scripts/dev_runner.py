"""Local development runner when Docker/Postgres/Redis are not running."""

import asyncio
import sys
from pathlib import Path

import fakeredis.aioredis
import uvicorn
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "services" / "api"))
sys.path.insert(0, str(ROOT / "services" / "worker"))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from worker.alerts import AlertEvaluator, HttpNotificationDispatcher  # noqa: E402
from worker.config import WorkerSettings  # noqa: E402
from worker.consumer import StreamConsumer  # noqa: E402
from worker.intelligence import DbEventProcessor  # noqa: E402


async def main() -> None:
    db_path = ROOT / "erris_dev.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    api_settings = Settings(
        erris_env="development",
        api_key_pepper="dev-pepper-change-in-production",
        jwt_secret_key="dev-jwt-secret-change-in-production-32bytes",
    )
    app = create_app(settings=api_settings, redis_client=redis, session_factory=session_factory)

    worker_settings = WorkerSettings(
        ingest_stream_key=api_settings.ingest_stream_key,
        ingest_dlq_key=api_settings.ingest_dlq_key,
        consumer_group="erris-dev-workers",
        consumer_name="dev-worker-1",
        block_ms=500,
    )
    evaluator = AlertEvaluator(HttpNotificationDispatcher())
    consumer = StreamConsumer(
        redis=redis,
        settings=worker_settings,
        processor=DbEventProcessor(session_factory, alert_evaluator=evaluator),
    )
    await consumer.ensure_group()

    stop_event = asyncio.Event()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="info"))

    worker_task = asyncio.create_task(consumer.run_forever(stop_event))
    try:
        await server.serve()
    finally:
        stop_event.set()
        worker_task.cancel()
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
