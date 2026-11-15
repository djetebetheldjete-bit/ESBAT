"""Client HTTP commun aux bases scientifiques : cache, journal des appels, erreurs explicites.

    body, meta = get_json(db, "worms", url, params)

- `body` vaut None quand la source répond « aucun résultat » (204 chez WoRMS, 404 sur une fiche).
- `meta` donne l'URL exacte, l'empreinte SHA-256 de la réponse, la date de lecture et l'origine
  (réseau ou cache) : de quoi citer précisément ce qui a été lu.
- Toute autre réponse lève `SourceError` avec un message lisible ; l'échec est journalisé.
"""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia import __version__
from taxonomia.core.config import get_settings
from taxonomia.core.db import SessionLocal
from taxonomia.modules.sources.models import SourceCache, SourceCall

# Remplacé dans les tests par un httpx.MockTransport : aucun appel réseau pendant les tests.
transport: httpx.BaseTransport | None = None

NO_CONTENT = {204}


class SourceError(RuntimeError):
    """Source indisponible, réponse refusée ou format inattendu. Le message est destiné à l'utilisateur."""


@dataclass(frozen=True)
class FetchMeta:
    source_key: str
    url: str
    status_code: int
    sha256: str | None
    fetched_at: datetime
    from_cache: bool

    def as_input(self) -> dict:
        return {"ref": self.url, "sha256": self.sha256, "source": self.source_key,
                "fetched_at": self.fetched_at.isoformat(), "from_cache": self.from_cache}


def _client() -> httpx.Client:
    s = get_settings()
    ua = f"TAXONOMIA-AI/{__version__} (marine biodiversity research platform"
    ua += f"; contact: {s.contact_email})" if s.contact_email else ")"
    return httpx.Client(timeout=httpx.Timeout(60, connect=15), follow_redirects=True,
                        headers={"User-Agent": ua, "Accept": "application/json"}, transport=transport)


def _log_call(**fields) -> None:
    """Journal indépendant de la transaction en cours : un échec reste tracé même après annulation."""
    with SessionLocal() as log_db:
        log_db.add(SourceCall(**fields))
        log_db.commit()


def _full_url(url: str, params: dict | None) -> str:
    return str(httpx.Request("GET", url, params={k: v for k, v in (params or {}).items() if v is not None}).url)


def get_json(db: Session, source_key: str, url: str, params: dict | None = None, *,
             use_cache: bool = True, missing_codes: set[int] | None = None) -> tuple[object | None, FetchMeta]:
    full = _full_url(url, params)
    key = hashlib.sha256(full.encode()).hexdigest()
    s = get_settings()
    no_content = NO_CONTENT | (missing_codes or set())

    if use_cache:
        hit = db.scalar(select(SourceCache).where(SourceCache.cache_key == key))
        if hit is not None and hit.fetched_at > datetime.now(UTC) - timedelta(hours=s.source_cache_hours):
            _log_call(source_key=source_key, url=full, status_code=hit.status_code, ok=True,
                      from_cache=True, size=len(hit.body), sha256=hit.sha256, duration_ms=0)
            meta = FetchMeta(source_key, full, hit.status_code, hit.sha256, hit.fetched_at, True)
            return (None if hit.status_code in no_content else json.loads(hit.body)), meta

    t0 = time.monotonic()
    name = source_key.upper()
    try:
        with _client() as c:
            r = c.get(full)
    except httpx.HTTPError as exc:
        _log_call(source_key=source_key, url=full, ok=False, error=f"{type(exc).__name__} : {exc}",
                  duration_ms=int((time.monotonic() - t0) * 1000))
        raise SourceError(f"{name} est injoignable ({type(exc).__name__}). Réessayez plus tard.") from exc
    log = {"source_key": source_key, "url": full, "status_code": r.status_code, "size": len(r.content),
           "duration_ms": int((time.monotonic() - t0) * 1000)}
    now = datetime.now(UTC)

    parsed: object | None = None
    if r.status_code in no_content:
        body = b""
    elif r.status_code == 200:
        try:
            parsed = r.json()
        except ValueError as exc:
            _log_call(**log, ok=False, error="Réponse non JSON")
            raise SourceError(f"{name} a renvoyé une réponse illisible (JSON attendu).") from exc
        body = r.content
    else:
        _log_call(**log, ok=False, error=r.text[:500])
        if r.status_code == 429:
            raise SourceError(f"{name} limite le nombre de requêtes : réessayez dans quelques minutes.")
        raise SourceError(f"{name} a répondu {r.status_code}. {r.text[:200]}".strip())

    digest = hashlib.sha256(body).hexdigest()
    _log_call(**log, ok=True, sha256=digest)
    cached = db.scalar(select(SourceCache).where(SourceCache.cache_key == key))
    if cached is None:
        cached = SourceCache(cache_key=key, source_key=source_key, url=full)
        db.add(cached)
    cached.status_code, cached.body, cached.sha256, cached.fetched_at = r.status_code, body, digest, now
    db.flush()
    meta = FetchMeta(source_key, full, r.status_code, digest, now, False)
    return parsed, meta
