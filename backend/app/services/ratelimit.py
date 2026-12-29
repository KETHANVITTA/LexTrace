"""Sliding-window rate limiter. In-process by default; Redis (sorted sets) when REDIS_URL is set,
so limits hold across several API workers. If Redis is unreachable the limiter falls back to in-process counting."""

import threading
import time
import uuid
from collections import defaultdict, deque

from ..config import get_settings
from ..logging_config import get_logger

log = get_logger("ratelimit")
_lock = threading.Lock()
_events: dict[str, deque] = defaultdict(deque)
_redis_client = None


def _redis():
    global _redis_client
    if _redis_client is None and get_settings().redis_url:
        import redis

        _redis_client = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1)
    return _redis_client


def _hit_memory(key: str, limit: int, window: int) -> tuple[bool, int]:
    now = time.monotonic()
    with _lock:
        q = _events[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False, max(1, int(window - (now - q[0])))
        q.append(now)
        return True, 0


def _hit_redis(r, key: str, limit: int, window: int) -> tuple[bool, int]:
    now = time.time()
    member = uuid.uuid4().hex
    k = f"rl:{key}"
    pipe = r.pipeline(transaction=True)
    pipe.zremrangebyscore(k, 0, now - window)
    pipe.zadd(k, {member: now})
    pipe.zcard(k)
    pipe.zrange(k, 0, 0, withscores=True)
    pipe.expire(k, window)
    _, _, count, oldest, _ = pipe.execute()
    if count > limit:
        r.zrem(k, member)  # this request doesn't count
        retry = int(window - (now - oldest[0][1])) if oldest else window
        return False, max(1, retry)
    return True, 0


def hit(key: str, limit: int, window: int = 3600) -> tuple[bool, int]:
    """Record a request. Returns (allowed, retry_after_seconds)."""
    r = _redis()
    if r is not None:
        try:
            return _hit_redis(r, key, limit, window)
        except Exception as exc:
            log.warning("redis_unavailable_falling_back", error=str(exc)[:100])
    return _hit_memory(key, limit, window)


def reset() -> None:
    global _redis_client
    with _lock:
        _events.clear()
    if _redis_client is not None:
        try:
            _redis_client.flushdb()
        except Exception:
            pass
