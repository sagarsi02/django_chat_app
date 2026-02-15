"""
Responsibility:
Provide a single managed Redis connection context for utility modules.
All Redis lifecycle and connection error handling should stay centralized here.
"""

from contextlib import asynccontextmanager
import logging

import redis.asyncio as redis
from django_chat_app import settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def redis_client(username=None):
    """
    Responsibility:
    Yield an active Redis client and guarantee proper close semantics.
    Raise RuntimeError with stable message format on connection failures.
    """
    client = None
    try:
        logger.info("[Username : %s]: Message ::Opening Redis connection to configured REDIS_URL", username)
        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        await client.ping()
        logger.info("[Username : %s]: Message ::Redis connection health check passed", username)
        yield client
    except Exception as exc:
        logger.error("[Username : %s]: Message ::Redis connection failed: %s", username, exc, exc_info=True)
        raise RuntimeError(f"Redis connection failed: {exc}") from exc
    finally:
        if client is not None:
            await client.aclose()
            logger.info("[Username : %s]: Message ::Redis connection closed", username)
