import asyncio
import signal

from redis.asyncio import Redis

from worker.config import get_worker_settings
from worker.consumer import StreamConsumer
from worker.processor import NoopEventProcessor


async def main() -> None:
    settings = get_worker_settings()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    consumer = StreamConsumer(
        redis=redis,
        settings=settings,
        processor=NoopEventProcessor(),
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    try:
        await consumer.run_forever(stop_event)
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
