"""API de l'Evidence Vault et du Hypothesis Generator.

Lecture : membres (pas les visiteurs, car un dossier contient des positions précises).
Création, rattachements, hypothèses, résultats : membres.
Statut d'une hypothèse et relecture du rapport : chercheur, taxonomiste ou administrateur, jamais sur son
propre travail pour la relecture.
"""

import json
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.observations.models import Observation
from taxonomia.modules.runs.models import Run
from taxonomia.modules.taxonomy.models import Taxon
from taxonomia.modules.vault import hypotheses as generator
from taxonomia.modules.vault.models import (
    HYPOTHESIS_STATUSES,
    RESULT_OUTCOMES,
    BibReference,
    Dossier,
    DossierEvent,
    Hypothesis,
    HypothesisResult,
)
from taxonomia.modules.vault.report import build_pdf
from taxonomia.modules.vault.service import assemble, content_hash, report_state

router = APIRouter(prefix="/vault", tags=["vault"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
reviewers = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE)

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
LINKABLE_RUNS = {"multisense.analysis", "evolution.tree", "difference.comparison"}


def _event(db: Session, d: Dossier, action: str, user: User, **details) -> None:
    db.add(DossierEvent(dossier_id=d.id, action=action, actor_id=user.id, details=details))


def _get(db: Session, dossier_id: uuid.UUID) -> Dossier:
    d = db.get(Dossier, dossier_id)
    if d is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dossier introuvable")
    return d


def _open(d: Dossier) -> None:
    if d.status != "ouvert":
        raise HTTPException(status.HTTP_409_CONFLICT, "Ce dossier est clos : il ne peut plus être modifié")


def _detail(db: Session, d: Dossier) -> dict:
    view = assemble(db, d)
    view["report"] = report_state(db, d, view)
    return view


class DossierIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    summary: str | None = Field(default=None, max_length=5000)
    observation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    taxon_id: uuid.UUID | None = None


class LinkIn(BaseModel):
    observation_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    run_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class ReferenceIn(BaseModel):
    citation: str = Field(min_length=10, max_length=2000)
    doi: str | None = Field(default=None, max_length=200)
    url: str | None = Field(default=None, max_length=500)

    @field_validator("doi")
    @classmethod
    def _doi(cls, v: str | None) -> str | None:
        if v:
            v = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", v.strip(), flags=re.I)
            if not DOI_RE.match(v):
                raise ValueError("DOI invalide (attendu : 10.xxxx/…)")
        return v or None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v and not re.match(r"^https?://", v.strip()):
            raise ValueError("L'adresse doit commencer par http:// ou https://")
        return v.strip() if v else None


class GenerateIn(BaseModel):
    observation_id: uuid.UUID


class ResultIn(BaseModel):
    outcome: str
    text: str = Field(min_length=10, max_length=5000)
    run_id: uuid.UUID | None = None
    file_id: uuid.UUID | None = None

    @field_validator("outcome")
    @classmethod
    def _o(cls, v: str) -> str:
        if v not in RESULT_OUTCOMES:
            raise ValueError("Résultat attendu : soutient, contredit ou neutre")
        return v


class StatusIn(BaseModel):
    status: str
    note: str = Field(min_length=10, max_length=3000)

    @field_validator("status")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in HYPOTHESIS_STATUSES:
            raise ValueError("Statut inconnu")
        return v


def _check_links(db: Session, obs_ids: list[uuid.UUID], run_ids: list[uuid.UUID]) -> None:
    for oid in obs_ids:
        if db.get(Observation, oid) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Observation {oid} introuvable")
    for rid in run_ids:
        r = db.get(Run, rid)
        if r is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Exécution {rid} introuvable")
        if r.kind not in LINKABLE_RUNS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Seules les analyses (Multi-Sense, arbres, comparaisons) peuvent être rattachées")


@router.post("/dossiers", status_code=201)
def create_dossier(body: DossierIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(members)) -> dict:
    _check_links(db, body.observation_ids, body.run_ids)
    if body.taxon_id and db.get(Taxon, body.taxon_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Taxon introuvable")
    d = Dossier(title=body.title.strip(), summary=body.summary, taxon_id=body.taxon_id, created_by=user.id,
                observation_ids=list(dict.fromkeys(str(x) for x in body.observation_ids)),
                run_ids=list(dict.fromkeys(str(x) for x in body.run_ids)))
    db.add(d)
    db.flush()
    _event(db, d, "creation", user, observations=d.observation_ids, analyses=d.run_ids)
    audit(db, "vault.create", actor=user, target=f"VLT-{d.number:04d}", request=request)
    db.commit()
    return _detail(db, d)


@router.get("/dossiers")
def list_dossiers(db: Session = Depends(get_db), user: User = Depends(members)) -> list[dict]:
    rows = db.scalars(select(Dossier).order_by(Dossier.number.desc()).limit(500)).all()
    counts = dict(db.execute(select(Hypothesis.dossier_id, func.count()).group_by(Hypothesis.dossier_id)).all())
    out = []
    for d in rows:
        creator = db.get(User, d.created_by) if d.created_by else None
        out.append({"id": str(d.id), "ref": f"VLT-{d.number:04d}", "title": d.title, "status": d.status,
                    "observations": len(d.observation_ids or []), "analyses": len(d.run_ids or []),
                    "hypotheses": counts.get(d.id, 0), "created_by": creator.full_name if creator else None,
                    "created_at": d.created_at.isoformat(), "reviewed": bool(d.report_reviewed_hash)})
    return out


@router.get("/dossiers/{dossier_id}")
def get_dossier(dossier_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    return _detail(db, _get(db, dossier_id))


@router.post("/dossiers/{dossier_id}/links")
def link(dossier_id: uuid.UUID, body: LinkIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    _check_links(db, body.observation_ids, body.run_ids)
    new_obs = [str(x) for x in body.observation_ids if str(x) not in (d.observation_ids or [])]
    new_runs = [str(x) for x in body.run_ids if str(x) not in (d.run_ids or [])]
    if not new_obs and not new_runs:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ces éléments sont déjà rattachés au dossier")
    d.observation_ids = [*(d.observation_ids or []), *new_obs]
    d.run_ids = [*(d.run_ids or []), *new_runs]
    _event(db, d, "rattachement", user, observations=new_obs, analyses=new_runs)
    db.commit()
    return _detail(db, d)


@router.post("/dossiers/{dossier_id}/references", status_code=201)
def add_reference(dossier_id: uuid.UUID, body: ReferenceIn, db: Session = Depends(get_db),
                  user: User = Depends(members)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    ref = BibReference(dossier_id=d.id, citation=body.citation.strip(), doi=body.doi, url=body.url, added_by=user.id)
    db.add(ref)
    _event(db, d, "reference", user, citation=ref.citation, doi=ref.doi)
    db.commit()
    return _detail(db, d)


@router.post("/dossiers/{dossier_id}/hypotheses/generate")
def generate_hypotheses(dossier_id: uuid.UUID, body: GenerateIn, db: Session = Depends(get_db),
                        user: User = Depends(members)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    if str(body.observation_id) not in (d.observation_ids or []):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cette observation n'est pas rattachée au dossier")
    obs = db.get(Observation, body.observation_id)
    proposal = generator.generate(db, obs)
    if not proposal["sufficient"]:
        return {"created": 0, "skipped": 0, "reason": proposal["reason"], "dossier": _detail(db, d)}
    existing = db.scalars(select(Hypothesis).where(Hypothesis.dossier_id == d.id)).all()
    open_keys = {(h.kind, h.statement) for h in existing if h.status == "ouverte"}
    rank = max((h.rank for h in existing), default=0)
    created = skipped = 0
    for p in proposal["hypotheses"]:
        if (p["kind"], p["statement"]) in open_keys:
            skipped += 1
            continue
        rank += 1
        db.add(Hypothesis(dossier_id=d.id, rank=rank, created_by=user.id,
                          generated_from={**p.get("generated_from", {}), "observation_id": str(obs.id)},
                          **{k: p[k] for k in ("kind", "statement", "evidence_for", "evidence_against", "missing",
                                                "analyses", "protocol")}))
        created += 1
    if created:
        _event(db, d, "hypotheses_generees", user, observation=f"OBS-{obs.number:04d}", nombre=created)
    db.commit()
    return {"created": created, "skipped": skipped, "reason": None, "dossier": _detail(db, d)}


def _hyp(db: Session, d: Dossier, hid: uuid.UUID) -> Hypothesis:
    h = db.get(Hypothesis, hid)
    if h is None or h.dossier_id != d.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hypothèse introuvable dans ce dossier")
    return h


@router.post("/dossiers/{dossier_id}/hypotheses/{hid}/results", status_code=201)
def add_result(dossier_id: uuid.UUID, hid: uuid.UUID, body: ResultIn, db: Session = Depends(get_db),
               user: User = Depends(members)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    h = _hyp(db, d, hid)
    if body.run_id and db.get(Run, body.run_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Exécution introuvable")
    if body.file_id and db.get(StoredFile, body.file_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Fichier introuvable")
    db.add(HypothesisResult(hypothesis_id=h.id, outcome=body.outcome, text=body.text.strip(), run_id=body.run_id,
                            file_id=body.file_id, recorded_by=user.id))
    _event(db, d, "resultat", user, hypothese=f"H{h.rank}", resultat=body.outcome)
    db.commit()
    return _detail(db, d)


@router.post("/dossiers/{dossier_id}/hypotheses/{hid}/status")
def set_status(dossier_id: uuid.UUID, hid: uuid.UUID, body: StatusIn, db: Session = Depends(get_db),
               user: User = Depends(reviewers)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    h = _hyp(db, d, hid)
    if h.created_by == user.id and body.status != "ouverte":
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Une hypothèse doit être tranchée par une autre personne que celle qui l'a ajoutée")
    outcomes = set(db.scalars(select(HypothesisResult.outcome).where(HypothesisResult.hypothesis_id == h.id)).all())
    if body.status == "soutenue" and "soutient" not in outcomes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Une hypothèse ne peut être déclarée soutenue sans résultat enregistré qui la soutient")
    if body.status == "refutee" and "contredit" not in outcomes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Une hypothèse ne peut être réfutée sans résultat enregistré qui la contredit")
    previous = h.status
    h.status, h.status_note = body.status, body.note.strip()
    _event(db, d, "statut_hypothese", user, hypothese=f"H{h.rank}", avant=previous, apres=body.status,
           note=h.status_note)
    db.commit()
    return _detail(db, d)


@router.post("/dossiers/{dossier_id}/close")
def close(dossier_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(reviewers)) -> dict:
    d = _get(db, dossier_id)
    _open(d)
    d.status = "clos"
    _event(db, d, "cloture", user)
    db.commit()
    return _detail(db, d)


@router.post("/dossiers/{dossier_id}/review")
def review(dossier_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
           user: User = Depends(reviewers)) -> dict:
    d = _get(db, dossier_id)
    if d.created_by == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, 
                            "Le rapport doit être relu par une autre personne que son auteur")
    view = assemble(db, d)
    h = content_hash(view)
    d.report_reviewed_by, d.report_reviewed_at, d.report_reviewed_hash = user.id, datetime.now(UTC), h
    _event(db, d, "relecture_rapport", user, empreinte=h)
    audit(db, "vault.review", actor=user, target=f"VLT-{d.number:04d}", request=request)
    db.commit()
    return _detail(db, d)


@router.get("/dossiers/{dossier_id}/export.json")
def export_json(dossier_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> Response:
    d = _get(db, dossier_id)
    view = _detail(db, d)
    body = json.dumps(view, ensure_ascii=False, indent=2, default=str)
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{view["ref"]}.json"'})


@router.get("/dossiers/{dossier_id}/report.pdf")
def report_pdf(dossier_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(members)) -> Response:
    d = _get(db, dossier_id)
    view = assemble(db, d)
    pdf = build_pdf(view, report_state(db, d, view))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{view["ref"]}.pdf"'})
