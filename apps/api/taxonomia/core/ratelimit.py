"""Limitation du nombre de tentatives (connexion, inscription).

Utilise Redis si REDIS_URL est configuré (obligatoire avec plusieurs processus API),
sinon un compteur en mémoire (suffisant pour un seul processus en développement).
"""

import threading
import time
from collections import defaultdict

from taxonomia.core.config import get_settings

try:
    import redis
except ImportError:  # pragma: no cover
    redis = None


class RateLimiter:
    def __init__(self) -> None:
        self._mem: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()
        self._redis = None
        url = get_settings().redis_url
        if url and redis is not None:
            self._redis = redis.Redis.from_url(url, socket_timeout=2)

    def hit(self, key: str, limit: int, window: int) -> bool:
        """Enregistre une tentative. Renvoie False si la limite est dépassée."""
        if self._redis is not None:
            try:
                k = f"rl:{key}"
                pipe = self._redis.pipeline()
                pipe.incr(k)
                pipe.expire(k, window, nx=True)
                count, _ = pipe.execute()
                return int(count) <= limit
            except Exception:  # Redis indisponible : on retombe sur la mémoire
                pass
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._mem[key] if now - t < window]
            hits.append(now)
            self._mem[key] = hits
            return len(hits) <= limit

    def reset(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(f"rl:{key}")
            except Exception:
                pass
        with self._lock:
            self._mem.pop(key, None)


limiter = RateLimiter()
