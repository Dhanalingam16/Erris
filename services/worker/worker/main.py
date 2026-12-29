import asyncio
import signal

from redis.asyncio import Redis

from app.database.session import create_engine_and_sessionmaker
from worker.alerts import AlertEvaluator, HttpNotificationDispatcher
from worker.config import get_worker_settings
from worker.consumer import StreamConsumer
from worker.intelligence import DbEventProcessor


async def main() -> None:
    settings = get_worker_settings()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    evaluator = AlertEvaluator(HttpNotificationDispatcher())
    consumer = StreamConsumer(
        redis=redis,
        settings=settings,
        processor=DbEventProcessor(session_factory, alert_evaluator=evaluator),
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    try:
        await consumer.run_forever(stop_event)
    finally:
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
