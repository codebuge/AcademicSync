"""
Projection/impact cache (design.md section 5).

Redis holds only derived data — projections and impact scores are always
recomputable from verified marks, so a flushed cache costs latency and
nothing else (rule.md section 9).

When Redis isn't configured this degrades to a no-op rather than an
in-process dict: a per-worker dict would go stale independently in each
uvicorn worker, and a dashboard showing yesterday's GPA is a correctness bug,
not a performance one.
"""
import json
import logging
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# Reuse the Redis connection already established for rate limiting rather
# than opening a second one.
try:
    from app.services.ocr import redis_client
except Exception:  # pragma: no cover - import-time safety only
    redis_client = None

CACHE_TTL_SECONDS = 900  # 15 min ceiling; explicit invalidation is the real path


def key_projection(student_id: str, goal_id: str) -> str:
    return "projection:" + str(student_id) + ":" + str(goal_id)


def key_impact(student_id: str) -> str:
    return "impact:" + str(student_id)


def key_dashboard(student_id: str) -> str:
    return "dashboard:" + str(student_id)


def get_cached(key: str) -> Optional[Any]:
    """Returns the cached value, or None on a miss or any Redis problem."""
    if redis_client is None:
        return None
    try:
        raw = redis_client.get(key)
        if raw is None:
            return None
        return json.loads(raw)
    except Exception as exc:
        logger.debug("Cache read failed for %s: %s", key, exc)
        return None


def set_cached(key: str, value: Any, ttl: int = CACHE_TTL_SECONDS) -> None:
    """Best-effort write. A cache failure never fails the request."""
    if redis_client is None:
        return
    try:
        redis_client.set(key, json.dumps(value, default=str), ex=ttl)
    except Exception as exc:
        logger.debug("Cache write failed for %s: %s", key, exc)


def cached_or_compute(key: str, compute: Callable[[], Any], ttl: int = CACHE_TTL_SECONDS) -> Any:
    hit = get_cached(key)
    if hit is not None:
        return hit
    value = compute()
    set_cached(key, value, ttl)
    return value


def invalidate_student(student_id: str) -> None:
    """
    Drops every derived entry for one student.

    Call this wherever a mark changes — that is this codebase's equivalent of
    the recalculate_gpa() trigger path. Missing a call here shows the student
    a stale GPA, which rule.md section 9 treats as a correctness bug, so the
    invalidation lives in the mark write paths rather than on a timer.
    """
    if redis_client is None:
        return
    try:
        keys = [key_impact(student_id), key_dashboard(student_id)]
        # Goal projections are keyed per goal; scan for this student's set.
        try:
            pattern = "projection:" + str(student_id) + ":*"
            found = redis_client.keys(pattern)
            if found:
                keys.extend(found if isinstance(found, list) else [found])
        except Exception:
            # Not every Redis-compatible backend exposes KEYS. The TTL is the
            # backstop when it doesn't.
            pass
        for key in keys:
            redis_client.delete(key)
    except Exception as exc:
        logger.debug("Cache invalidation failed for student %s: %s", student_id, exc)
