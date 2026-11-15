"""Enregistrement des exécutions : qui, quand, quel code, quels paramètres, quelles données.

Deux façons de lancer une exécution :
  - immédiatement (`tracked_run`), par exemple en ligne de commande ;
  - en file d'attente (`queue_run`), exécutée ensuite par le worker (`execute_run`).
Dans les deux cas, l'exécution est enregistrée en base AVANT le traitement : un échec reste tracé.
"""

import os
import platform
import subprocess
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import lru_cache
from importlib import metadata
from pathlib import Path

from sqlalchemy.orm import Session

from taxonomia import __version__
from taxonomia.modules.accounts.models import User
from taxonomia.modules.runs.models import Run, RunStatus

_TRACKED_PACKAGES = ("fastapi", "sqlalchemy", "geoalchemy2", "shapely", "httpx")


def sha256_file(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@lru_cache
def code_version() -> str:
    """Commit Git du code exécuté. En conteneur, fourni par TAXONOMIA_GIT_COMMIT au build."""
    env = os.environ.get("TAXONOMIA_GIT_COMMIT")
    if env:
        return env
    try:
        root = Path(__file__).resolve().parents[4]
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short=12", "HEAD"],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout.strip()
        return f"{commit}+modifications-non-enregistrees" if dirty else commit
    except (OSError, subprocess.SubprocessError):
        return "inconnu"


def environment() -> dict:
    versions = {}
    for pkg in _TRACKED_PACKAGES:
        try:
            versions[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            pass
    return {"python": platform.python_version(), "packages": versions}


class RunRecorder:
    def __init__(self, db: Session, run: Run) -> None:
        self.db = db
        self.run = run
        self._log: list[str] = []

    def log(self, message: str) -> None:
        stamp = datetime.now(UTC).strftime("%H:%M:%S")
        self._log.append(f"[{stamp}] {message}")

    def add_input(self, ref: str, path: Path | None = None, *, sha256: str | None = None,
                  nature: str | None = None, extra: dict | None = None) -> str:
        digest = sha256 or (sha256_file(path) if path else None)
        entry = {"ref": ref, "sha256": digest, "nature": nature}
        if path is not None:
            entry["size"] = path.stat().st_size
        if extra:
            entry.update(extra)
        self.run.inputs = [*self.run.inputs, entry]
        return digest or ""

    def set_outputs(self, **outputs) -> None:
        self.run.outputs = {**self.run.outputs, **outputs}


def _new_run(kind: str, title: str, params: dict | None, trigger: str, user: User | None,
             status: RunStatus) -> Run:
    return Run(
        kind=kind, title=title, status=status.value, trigger=trigger,
        started_by=user.id if user else None, code_version=code_version(),
        app_version=__version__, environment=environment(), params=params or {},
        inputs=[], outputs={}, log="",
    )


def queue_run(db: Session, *, kind: str, title: str, params: dict, trigger: str = "api",
              user: User | None = None) -> Run:
    run = _new_run(kind, title, params, trigger, user, RunStatus.EN_ATTENTE)
    db.add(run)
    db.commit()
    return run


@contextmanager
def execute_run(db: Session, run: Run) -> Iterator[RunRecorder]:
    """Exécute une exécution existante ; réussite ou échec sont enregistrés dans tous les cas.

    En cas d'échec, les changements métier sont annulés (rollback) mais l'exécution reste en base,
    marquée « échouée » avec l'erreur, le journal et les entrées déjà enregistrées.
    """
    run.status = RunStatus.EN_COURS.value
    run.started_at = datetime.now(UTC)
    # La version du code et l'environnement sont ceux du processus qui exécute réellement
    run.code_version = code_version()
    run.environment = environment()
    db.commit()
    rec = RunRecorder(db, run)
    try:
        yield rec
    except Exception as exc:
        inputs, outputs = list(run.inputs), dict(run.outputs)
        db.rollback()
        db.refresh(run)
        run.status = RunStatus.ECHOUEE.value
        run.inputs = inputs
        run.outputs = outputs
        run.error = f"{type(exc).__name__} : {exc}"
        run.log = "\n".join([*rec._log, "Trace technique :", *traceback.format_exception(exc)]).strip()
        run.finished_at = datetime.now(UTC)
        db.commit()
        raise
    run.status = RunStatus.REUSSIE.value
    run.log = "\n".join(rec._log)
    run.finished_at = datetime.now(UTC)
    db.commit()


@contextmanager
def tracked_run(
    db: Session, *, kind: str, title: str, params: dict | None = None,
    trigger: str = "api", user: User | None = None,
) -> Iterator[RunRecorder]:
    """Crée et exécute immédiatement une exécution tracée."""
    run = _new_run(kind, title, params, trigger, user, RunStatus.EN_COURS)
    db.add(run)
    db.commit()
    with execute_run(db, run) as rec:
        yield rec


REPLAYABLE_KINDS: set[str] = set()  # analyses rejouables : à partir de la phase 2


def replay_run(db: Session, original: Run, *, user: User | None, trigger: str = "api") -> Run:
    """Met en file un rejeu : mêmes type et paramètres, avec le code et les données actuels.

    La comparaison avec l'original (empreinte des résultats et des entrées) dit si le résultat
    est reproduit à l'identique, et sinon si ce sont les données d'entrée ou le code qui ont changé.
    """
    if original.kind not in REPLAYABLE_KINDS:
        raise ValueError(f"Les exécutions de type « {original.kind} » ne se rejouent pas")
    if original.status != RunStatus.REUSSIE.value:
        raise ValueError("Seule une exécution réussie peut être rejouée")
    run = _new_run(original.kind, f"Rejeu : {original.title}", dict(original.params), trigger, user,
                   RunStatus.EN_ATTENTE)
    run.replay_of = original.id
    db.add(run)
    db.commit()
    return run


def compare_with_original(original: Run, replay: Run) -> dict:
    o, r = original.outputs or {}, replay.outputs or {}
    if replay.status != RunStatus.REUSSIE.value:
        return {"state": replay.status, "identical_results": None, "identical_inputs": None,
                "same_code": original.code_version == replay.code_version}
    same_results = bool(o.get("results_sha256")) and o.get("results_sha256") == r.get("results_sha256")
    same_inputs = bool(o.get("inputs_sha256")) and o.get("inputs_sha256") == r.get("inputs_sha256")
    if same_results:
        verdict = "Résultat reproduit à l'identique."
    elif not same_inputs:
        verdict = "Résultat différent : les données d'entrée ont changé depuis l'exécution d'origine."
    elif original.code_version != replay.code_version:
        verdict = "Résultat différent avec les mêmes données : la version du code a changé."
    else:
        verdict = "Résultat différent avec les mêmes données et le même code : à examiner."
    return {"state": "reussie", "identical_results": same_results, "identical_inputs": same_inputs,
            "same_code": original.code_version == replay.code_version, "verdict": verdict}
