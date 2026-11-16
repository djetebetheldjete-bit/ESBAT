"""Client HTTP commun aux bases scientifiques : cache, journal des appels, débit, erreurs explicites.

    body, meta = get_json(db, "worms", url, params)
    text, meta = get_text(db, "ncbi", url, params)          # FASTA, TSV, XML…
    text, meta = post_form(db, "blast", url, data)          # soumission BLAST

- Le corps vaut None quand la source répond « aucun résultat » (204, ou code déclaré dans missing_codes).
- `meta` donne l'URL exacte, l'empreinte SHA-256 de la réponse, la date de lecture et l'origine
  (réseau ou cache) : de quoi citer précisément ce qui a été lu.
- Toute autre réponse lève `SourceError` avec un message lisible ; l'échec est journalisé.
- Débit : un intervalle minimal entre deux appels est imposé par source (règles des fournisseurs).
"""

import hashlib
import json
import threading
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
# Mis à False dans les tests pour ne pas attendre entre deux appels simulés.
throttle = True

NO_CONTENT = {204}
_LAST_CALL: dict[str, float] = {}
_LOCK = threading.Lock()


def min_interval(source_key: str) -> float:
    """Intervalle minimal entre deux requêtes, selon les règles publiées par chaque fournisseur."""
    if source_key == "ncbi":  # 3 requêtes/s sans clé, 10 avec
        return 0.11 if get_settings().ncbi_api_key else 0.34
    if source_key == "blast":  # BLAST : au plus une requête toutes les 10 secondes
        return 10.0
    return 0.0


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
    return httpx.Client(timeout=httpx.Timeout(120, connect=15), follow_redirects=True,
                        headers={"User-Agent": ua}, transport=transport)


def _log_call(**fields) -> None:
    """Journal indépendant de la transaction en cours : un échec reste tracé même après annulation."""
    with SessionLocal() as log_db:
        log_db.add(SourceCall(**fields))
        log_db.commit()


def _wait_turn(source_key: str) -> None:
    gap = min_interval(source_key)
    if not throttle or gap <= 0:
        return
    with _LOCK:
        wait = _LAST_CALL.get(source_key, 0.0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _LAST_CALL[source_key] = time.monotonic()


def _full_url(url: str, params: dict | None) -> str:
    return str(httpx.Request("GET", url, params={k: v for k, v in (params or {}).items() if v is not None}).url)


# Paramètres secrets (clé NCBI…) : envoyés à la source, jamais écrits dans les journaux, le cache ou la provenance.
SECRET_PARAMS = {"api_key", "key", "token", "password"}


def _masked(url: str, params: dict | None) -> tuple[str, list[str]]:
    secrets = [str(v) for k, v in (params or {}).items() if k in SECRET_PARAMS and v]
    shown = {k: ("***" if k in SECRET_PARAMS and v else v) for k, v in (params or {}).items()}
    return _full_url(url, shown), secrets


def _scrub(text: str, secrets: list[str]) -> str:
    for sec in secrets:
        text = text.replace(sec, "***")
    return text


def _fetch(db: Session, source_key: str, url: str, params: dict | None, *, parse: str, use_cache: bool,
           missing_codes: set[int] | None, method: str = "GET", data: dict | None = None):
    full = _full_url(url, params)  # adresse réellement appelée
    shown, secrets = _masked(url, params)  # adresse conservée (journal, cache, provenance)
    key = hashlib.sha256((method + " " + shown + " " + json.dumps(data or {}, sort_keys=True)).encode()).hexdigest()
    s = get_settings()
    no_content = NO_CONTENT | (missing_codes or set())
    name = source_key.upper()

    def decode(code: int, body: bytes):
        if code in no_content:
            return None
        if parse == "json":
            return json.loads(body)
        return body.decode("utf-8", errors="replace")

    if use_cache and method == "GET":
        hit = db.scalar(select(SourceCache).where(SourceCache.cache_key == key))
        if hit is not None and hit.fetched_at > datetime.now(UTC) - timedelta(hours=s.source_cache_hours):
            _log_call(source_key=source_key, url=shown, status_code=hit.status_code, ok=True,
                      from_cache=True, size=len(hit.body), sha256=hit.sha256, duration_ms=0)
            return decode(hit.status_code, hit.body), FetchMeta(source_key, shown, hit.status_code, hit.sha256,
                                                                hit.fetched_at, True)

    _wait_turn(source_key)
    t0 = time.monotonic()
    try:
        with _client() as c:
            r = c.request(method, full, data=data,
                          headers={"Accept": "application/json"} if parse == "json" else None)
    except httpx.HTTPError as exc:
        _log_call(source_key=source_key, url=shown, ok=False, error=_scrub(f"{type(exc).__name__} : {exc}", secrets),
                  duration_ms=int((time.monotonic() - t0) * 1000))
        raise SourceError(f"{name} est injoignable ({type(exc).__name__}). Réessayez plus tard.") from exc
    log = {"source_key": source_key, "url": shown, "status_code": r.status_code, "size": len(r.content),
           "duration_ms": int((time.monotonic() - t0) * 1000)}
    now = datetime.now(UTC)

    if r.status_code in no_content:
        body = b""
    elif r.status_code == 200:
        body = r.content
        if parse == "json":
            try:
                json.loads(body)
            except ValueError as exc:
                _log_call(**log, ok=False, error="Réponse non JSON")
                raise SourceError(f"{name} a renvoyé une réponse illisible (JSON attendu).") from exc
    else:
        _log_call(**log, ok=False, error=_scrub(r.text[:500], secrets))
        if r.status_code == 429:
            raise SourceError(f"{name} limite le nombre de requêtes : réessayez dans quelques minutes.")
        raise SourceError(_scrub(f"{name} a répondu {r.status_code}. {r.text[:200]}", secrets).strip())

    digest = hashlib.sha256(body).hexdigest()
    _log_call(**log, ok=True, sha256=digest)
    if method == "GET":
        cached = db.scalar(select(SourceCache).where(SourceCache.cache_key == key))
        if cached is None:
            cached = SourceCache(cache_key=key, source_key=source_key, url=shown)
            db.add(cached)
        cached.status_code, cached.body, cached.sha256, cached.fetched_at = r.status_code, body, digest, now
        db.flush()
    return decode(r.status_code, body), FetchMeta(source_key, shown, r.status_code, digest, now, False)


def get_json(db: Session, source_key: str, url: str, params: dict | None = None, *,
             use_cache: bool = True, missing_codes: set[int] | None = None) -> tuple[object | None, FetchMeta]:
    return _fetch(db, source_key, url, params, parse="json", use_cache=use_cache, missing_codes=missing_codes)


def get_text(db: Session, source_key: str, url: str, params: dict | None = None, *,
             use_cache: bool = True, missing_codes: set[int] | None = None) -> tuple[str | None, FetchMeta]:
    return _fetch(db, source_key, url, params, parse="text", use_cache=use_cache, missing_codes=missing_codes)


def post_form(db: Session, source_key: str, url: str, data: dict) -> tuple[str | None, FetchMeta]:
    return _fetch(db, source_key, url, None, parse="text", use_cache=False, missing_codes=None, method="POST",
                  data=data)
