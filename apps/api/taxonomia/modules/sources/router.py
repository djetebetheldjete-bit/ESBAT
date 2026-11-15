"""État des connexions aux bases scientifiques, calculé à partir du journal réel des appels."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.modules.sources.models import SourceCall
from taxonomia.modules.sources.registry import SOURCES

router = APIRouter(prefix="/sources", tags=["sources"])


def source_status(db: Session) -> list[dict]:
    since = datetime.now(UTC) - timedelta(hours=24)
    out = []
    for s in SOURCES:
        last_ok = db.scalar(select(func.max(SourceCall.called_at)).where(
            SourceCall.source_key == s.key, SourceCall.ok.is_(True), SourceCall.from_cache.is_(False)))
        last_err = db.scalars(select(SourceCall).where(SourceCall.source_key == s.key, SourceCall.ok.is_(False))
                              .order_by(SourceCall.called_at.desc()).limit(1)).first()
        n24, ok24 = db.execute(select(func.count(), func.count().filter(SourceCall.ok.is_(True))).where(
            SourceCall.source_key == s.key, SourceCall.from_cache.is_(False), SourceCall.called_at >= since)).one()
        if not s.connected:
            state, label = "prevue", f"Prévue (phase {s.phase})"
        elif last_ok is None and last_err is None:
            state, label = "jamais_appelee", "Connectée, jamais interrogée"
        elif last_err is not None and (last_ok is None or last_err.called_at > last_ok):
            state, label = "erreur", "Dernier appel en échec"
        else:
            state, label = "ok", "Dernier appel réussi"
        out.append({
            "key": s.key, "name": s.name, "provider": s.provider, "role": s.role, "url": s.url,
            "docs_url": s.docs_url, "terms": s.terms, "phase": s.phase, "connected": s.connected,
            "state": state, "state_label": label,
            "last_success_at": last_ok, "last_error_at": last_err.called_at if last_err else None,
            "last_error": last_err.error[:300] if last_err and last_err.error else None,
            "calls_24h": n24, "successful_calls_24h": ok24,
        })
    return out


@router.get("")
def list_sources(db: Session = Depends(get_db)) -> list[dict]:
    return source_status(db)
