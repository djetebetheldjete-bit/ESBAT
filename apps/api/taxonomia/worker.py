"""Worker TAXONOMIA : exécute les exécutions en file d'attente (table runs, statut « en_attente »).

    python -m taxonomia.worker            # boucle continue
    python -m taxonomia.worker --once     # traite la file puis s'arrête

La file est la base PostgreSQL elle-même (SELECT … FOR UPDATE SKIP LOCKED) : plusieurs workers
peuvent tourner en parallèle sans traiter deux fois la même exécution.
"""

import argparse
import logging
import time
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import SessionLocal
from taxonomia.modules.genetics import references
from taxonomia.modules.observations import multisense
from taxonomia.modules.runs.models import Run, RunStatus
from taxonomia.modules.runs.service import RunRecorder, execute_run
from taxonomia.modules.taxonomy import gbif, obis, worms

log = logging.getLogger("taxonomia.worker")

HANDLERS: dict[str, Callable[[Session, RunRecorder], dict]] = {
    "worms.import": worms.run_import,
    "obis.occurrences": obis.run_import,
    "gbif.occurrences": gbif.run_import,
    "genetics.references": references.run_import,
    "multisense.analysis": multisense.run_analysis,
}


def claim_next(db: Session) -> Run | None:
    return db.scalars(
        select(Run).where(Run.status == RunStatus.EN_ATTENTE.value)
        .order_by(Run.started_at).limit(1).with_for_update(skip_locked=True)
    ).first()


def process_one(db: Session) -> bool:
    run = claim_next(db)
    if run is None:
        db.rollback()
        return False
    handler = HANDLERS.get(run.kind)
    log.info("Exécution %s (%s)", run.id, run.kind)
    try:
        with execute_run(db, run) as rec:
            if handler is None:
                raise RuntimeError(f"Aucun traitement connu pour le type « {run.kind} »")
            handler(db, rec)
    except Exception:  # l'échec est déjà enregistré dans l'exécution
        log.exception("Échec de l'exécution %s", run.id)
    return True


def main() -> None:
    p = argparse.ArgumentParser(description="Worker TAXONOMIA AI")
    p.add_argument("--once", action="store_true", help="traite la file puis s'arrête")
    p.add_argument("--poll", type=float, default=5.0, help="intervalle d'interrogation (s)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    while True:
        with SessionLocal() as db:
            worked = process_one(db)
        if not worked:
            if args.once:
                return
            time.sleep(args.poll)


if __name__ == "__main__":
    main()
