"""Redis + RQ client factories."""

from __future__ import annotations

from functools import lru_cache

import redis
from rq import Queue

from revops_hub.config import get_settings


@lru_cache(maxsize=1)
def get_redis() -> redis.Redis:
    settings = get_settings()
    return redis.Redis.from_url(settings.redis_url)


@lru_cache(maxsize=1)
def get_queue() -> Queue:
    settings = get_settings()
    return Queue(settings.rq_queue_default, connection=get_redis())


@lru_cache(maxsize=1)
def get_dlq_queue() -> Queue:
    settings = get_settings()
    return Queue(settings.rq_queue_dlq, connection=get_redis())
