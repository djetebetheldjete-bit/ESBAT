"""API du laboratoire du prototype (phase 5)."""

import re
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.core.db import get_db
from taxonomia.core.deps import audit, require_roles
from taxonomia.modules.accounts.models import Role, User
from taxonomia.modules.deep.models import Vehicle
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.prototype.models import (
    COMPONENT_STATUSES,
    MAINTENANCE_KINDS,
    REQ_CATEGORIES,
    TEST_KINDS,
    VERIFICATION,
    Component,
    MaintenanceEntry,
    Requirement,
    TestCampaign,
)

router = APIRouter(prefix="/prototype", tags=["prototype"])
members = require_roles(Role.ADMIN, Role.CHERCHEUR, Role.TAXONOMISTE, Role.ETUDIANT)
reviewers = require_roles(Role.ADMIN, Role.CHERCHEUR)
admins = require_roles(Role.ADMIN)

OUTCOMES = ("conforme", "non_conforme", "non_teste")


def _name(db: Session, uid) -> str | None:
    u = db.get(User, uid) if uid else None
    return u.full_name if u else None


def _one_of(v: str, allowed: tuple[str, ...], what: str) -> str:
    if v not in allowed:
        raise ValueError(f"{what} attendu : {', '.join(allowed)}")
    return v


# ---------------------------------------------------------------- exigences

class RequirementIn(BaseModel):
    category: str
    statement: str = Field(min_length=10, max_length=2000)
    rationale: str | None = Field(default=None, max_length=3000)
    source: str | None = Field(default=None, max_length=300)
    verification: str = "essai"

    @model_validator(mode="after")
    def _v(self):
        _one_of(self.category, REQ_CATEGORIES, "Catégorie")
        _one_of(self.verification, VERIFICATION, "Méthode de vérification")
        return self


class DecisionIn(BaseModel):
    decision: str
    note: str = Field(min_length=10, max_length=2000)


def _req_view(db: Session, r: Requirement) -> dict:
    tests = db.scalars(select(TestCampaign).where(TestCampaign.requirement_ids.contains([str(r.id)]))).all()
    return {"id": str(r.id), "ref": f"EX-{r.number:03d}", "category": r.category, "statement": r.statement,
            "rationale": r.rationale, "source": r.source, "verification": r.verification, "status": r.status,
            "status_note": r.status_note, "created_by": _name(db, r.created_by),
            "created_by_id": str(r.created_by) if r.created_by else None, "validated_by": _name(db, r.validated_by),
            "tests": [{"id": str(t.id), "ref": f"ES-{t.number:03d}", "status": t.status,
                       "outcome": next((x["outcome"] for x in t.results if x["requirement_id"] == str(r.id)), None)}
                      for t in tests]}


@router.get("/requirements")
def list_requirements(db: Session = Depends(get_db), user: User = Depends(members)) -> list[dict]:
    return [_req_view(db, r) for r in db.scalars(select(Requirement).order_by(Requirement.number)).all()]


@router.post("/requirements", status_code=201)
def create_requirement(body: RequirementIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    r = Requirement(**body.model_dump(), created_by=user.id)
    db.add(r)
    db.commit()
    return _req_view(db, r)


@router.post("/requirements/{rid}/decision")
def decide_requirement(rid: uuid.UUID, body: DecisionIn, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(reviewers)) -> dict:
    """valider (par une autre personne que l'auteur) ou abandonner, avec un motif."""
    r = db.get(Requirement, rid)
    if r is None:
        raise HTTPException(404, "Exigence introuvable")
    if body.decision == "valider":
        if r.status != "proposee":
            raise HTTPException(409, "Seule une exigence proposée peut être validée")
        if r.created_by == user.id:
            raise HTTPException(403, "Une exigence est validée par une autre personne que son auteur")
        r.status, r.validated_by = "validee", user.id
    elif body.decision == "abandonner":
        if r.status == "abandonnee":
            raise HTTPException(409, "Exigence déjà abandonnée")
        r.status = "abandonnee"
    else:
        raise HTTPException(422, "Décision attendue : valider ou abandonner")
    r.status_note = body.note.strip()
    audit(db, f"requirement.{body.decision}", actor=user, target=f"EX-{r.number:03d}", request=request,
          details={"note": r.status_note})
    db.commit()
    return _req_view(db, r)


# ---------------------------------------------------------------- nomenclature

class ComponentIn(BaseModel):
    subsystem: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=200)
    reference: str | None = Field(default=None, max_length=200)
    supplier: str | None = Field(default=None, max_length=200)
    quantity: int = Field(default=1, ge=1, le=100000)
    unit_cost: float | None = Field(default=None, ge=0)
    currency: str | None = None
    cost_source: str | None = Field(default=None, max_length=300)
    status: str = "a_choisir"
    datasheet_url: str | None = Field(default=None, max_length=500)
    requirement_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    notes: str | None = Field(default=None, max_length=3000)

    @model_validator(mode="after")
    def _v(self):
        _one_of(self.status, COMPONENT_STATUSES, "Statut")
        if self.currency is not None and not re.fullmatch(r"[A-Z]{3}", self.currency):
            raise ValueError("Devise : code ISO 4217 en trois lettres (XOF, EUR, USD…)")
        if self.unit_cost is not None and (self.currency is None or not (self.cost_source or "").strip()):
            raise ValueError("Un coût s'accompagne de sa devise et de sa source (devis ou facture)")
        if self.datasheet_url and not self.datasheet_url.startswith(("https://", "http://")):
            raise ValueError("Adresse de fiche technique invalide")
        return self


def _component_view(c: Component) -> dict:
    return {"id": str(c.id), "subsystem": c.subsystem, "name": c.name, "reference": c.reference,
            "supplier": c.supplier, "quantity": c.quantity, "unit_cost": c.unit_cost, "currency": c.currency,
            "cost_source": c.cost_source, "total": c.unit_cost * c.quantity if c.unit_cost is not None else None,
            "status": c.status, "datasheet_url": c.datasheet_url, "requirement_ids": c.requirement_ids,
            "notes": c.notes, "updated_at": c.updated_at}


def _budget(rows: list[Component]) -> dict:
    """Totaux par devise, sans conversion (aucun taux de change n'est supposé)."""
    by_cur: dict[str, dict] = defaultdict(lambda: {"engage": 0.0, "prevu": 0.0})
    unpriced = 0
    for c in rows:
        if c.status == "rejete":
            continue
        if c.unit_cost is None:
            unpriced += 1
            continue
        key = "engage" if c.status in ("commande", "recu", "installe") else "prevu"
        by_cur[c.currency][key] += c.unit_cost * c.quantity
    return {"by_currency": [{"currency": k, **v} for k, v in sorted(by_cur.items())], "unpriced": unpriced,
            "note": "Totaux par devise, sans conversion. « Engagé » : commandé, reçu ou installé ; « prévu » : "
                    "devis ou à choisir."}


@router.get("/components")
def list_components(db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    rows = db.scalars(select(Component).order_by(Component.subsystem, Component.name)).all()
    return {"items": [_component_view(c) for c in rows], "budget": _budget(rows)}


def _save_component(db: Session, c: Component, body: ComponentIn) -> None:
    for rid in body.requirement_ids:
        if db.get(Requirement, rid) is None:
            raise HTTPException(404, "Exigence introuvable")
    for k, v in body.model_dump().items():
        setattr(c, k, [str(x) for x in v] if k == "requirement_ids" else v)


@router.post("/components", status_code=201)
def create_component(body: ComponentIn, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(members)) -> dict:
    c = Component(created_by=user.id)
    _save_component(db, c, body)
    db.add(c)
    db.flush()
    audit(db, "component.create", actor=user, target=c.name, request=request, details=body.model_dump(mode="json"))
    db.commit()
    return _component_view(c)


@router.put("/components/{cid}")
def update_component(cid: uuid.UUID, body: ComponentIn, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(members)) -> dict:
    c = db.get(Component, cid)
    if c is None:
        raise HTTPException(404, "Composant introuvable")
    before = _component_view(c)
    _save_component(db, c, body)
    audit(db, "component.update", actor=user, target=c.name, request=request,
          details={"avant": {k: before[k] for k in ("status", "unit_cost", "currency", "quantity", "supplier")},
                   "apres": body.model_dump(mode="json", include={"status", "unit_cost", "currency", "quantity",
                                                                   "supplier"})})
    db.commit()
    return _component_view(c)


# ---------------------------------------------------------------- essais

class TestIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    kind: str
    vehicle_id: uuid.UUID | None = None
    planned_date: date | None = None
    location: str | None = Field(default=None, max_length=300)
    procedure: str = Field(min_length=20, max_length=10000)
    requirement_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @field_validator("kind")
    @classmethod
    def _k(cls, v: str) -> str:
        return _one_of(v, TEST_KINDS, "Type d'essai")


class ResultLine(BaseModel):
    requirement_id: uuid.UUID
    outcome: str
    measured: str | None = Field(default=None, max_length=300)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("outcome")
    @classmethod
    def _o(cls, v: str) -> str:
        return _one_of(v, OUTCOMES, "Résultat")


class ExecutionIn(BaseModel):
    executed_at: datetime
    conducted_by: str = Field(min_length=2, max_length=300)
    results: list[ResultLine] = Field(min_length=1)
    conclusion: str = Field(min_length=10, max_length=5000)
    max_depth_tested_m: float | None = Field(default=None, gt=0, le=12000)
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)

    @field_validator("executed_at")
    @classmethod
    def _t(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("La date d'exécution doit préciser son fuseau")
        if v > datetime.now(UTC):
            raise ValueError("Un essai ne peut pas être enregistré avant d'avoir eu lieu")
        return v


class CertifyIn(BaseModel):
    operating_depth_m: float = Field(gt=0, le=12000)
    note: str = Field(min_length=10, max_length=2000)


def _test_view(db: Session, t: TestCampaign) -> dict:
    reqs = {str(r.id): r for r in db.scalars(select(Requirement).where(
        Requirement.id.in_([uuid.UUID(x) for x in t.requirement_ids or []])))}
    v = db.get(Vehicle, t.vehicle_id) if t.vehicle_id else None
    files = db.scalars(select(StoredFile).where(StoredFile.id.in_([uuid.UUID(f) for f in t.file_ids or []]))).all()
    return {"id": str(t.id), "ref": f"ES-{t.number:03d}", "title": t.title, "kind": t.kind, "status": t.status,
            "vehicle": {"id": str(v.id), "name": v.name} if v else None, "planned_date": t.planned_date,
            "location": t.location, "procedure": t.procedure,
            "requirements": [{"id": k, "ref": f"EX-{r.number:03d}", "statement": r.statement}
                             for k, r in reqs.items()],
            "executed_at": t.executed_at, "conducted_by": t.conducted_by, "results": t.results,
            "conclusion": t.conclusion, "max_depth_tested_m": t.max_depth_tested_m,
            "files": [{"id": str(f.id), "name": f.original_name, "sha256": f.sha256} for f in files],
            "created_by": _name(db, t.created_by), "recorded_by": _name(db, t.recorded_by),
            "recorded_by_id": str(t.recorded_by) if t.recorded_by else None,
            "reviewed_by": _name(db, t.reviewed_by), "reviewed_at": t.reviewed_at, "review_note": t.review_note}


@router.get("/tests")
def list_tests(db: Session = Depends(get_db), user: User = Depends(members)) -> list[dict]:
    return [_test_view(db, t) for t in db.scalars(select(TestCampaign).order_by(TestCampaign.number.desc())).all()]


@router.post("/tests", status_code=201)
def create_test(body: TestIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    for rid in body.requirement_ids:
        r = db.get(Requirement, rid)
        if r is None:
            raise HTTPException(404, "Exigence introuvable")
        if r.status == "abandonnee":
            raise HTTPException(422, f"EX-{r.number:03d} est abandonnée")
    if body.vehicle_id and db.get(Vehicle, body.vehicle_id) is None:
        raise HTTPException(404, "Véhicule introuvable")
    t = TestCampaign(**body.model_dump(exclude={"requirement_ids"}),
                     requirement_ids=list(dict.fromkeys(str(x) for x in body.requirement_ids)), created_by=user.id)
    db.add(t)
    db.commit()
    return _test_view(db, t)


def _test(db: Session, tid: uuid.UUID) -> TestCampaign:
    t = db.get(TestCampaign, tid)
    if t is None:
        raise HTTPException(404, "Essai introuvable")
    return t


@router.post("/tests/{tid}/results")
def record_results(tid: uuid.UUID, body: ExecutionIn, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(members)) -> dict:
    t = _test(db, tid)
    if t.status != "planifie":
        raise HTTPException(409, "Les résultats de cet essai sont déjà enregistrés")
    expected = set(t.requirement_ids)
    given = [str(x.requirement_id) for x in body.results]
    if set(given) != expected or len(given) != len(expected):
        raise HTTPException(422, "Un résultat par exigence de l'essai, ni plus ni moins")
    if t.kind == "pression" and body.max_depth_tested_m is None:
        raise HTTPException(422, "Essai en caisson : indiquez la profondeur équivalente atteinte")
    for fid in body.file_ids:
        if db.get(StoredFile, fid) is None:
            raise HTTPException(404, "Fichier introuvable")
    t.executed_at, t.conducted_by, t.conclusion = body.executed_at, body.conducted_by.strip(), body.conclusion.strip()
    t.results = [x.model_dump(mode="json") for x in body.results]
    t.max_depth_tested_m = body.max_depth_tested_m
    t.file_ids = [str(f) for f in body.file_ids]
    t.status, t.recorded_by = "realise", user.id
    audit(db, "test.results", actor=user, target=f"ES-{t.number:03d}", request=request)
    db.commit()
    return _test_view(db, t)


@router.post("/tests/{tid}/review")
def review_test(tid: uuid.UUID, body: DecisionIn, request: Request, db: Session = Depends(get_db),
                user: User = Depends(reviewers)) -> dict:
    """Relecture par une autre personne que celle qui a saisi les résultats ; met à jour les exigences."""
    t = _test(db, tid)
    if t.status != "realise":
        raise HTTPException(409, "Seul un essai réalisé, pas encore relu, peut être relu")
    if t.recorded_by == user.id:
        raise HTTPException(403, "Un essai est relu par une autre personne que celle qui a saisi ses résultats")
    if body.decision != "accepter":
        raise HTTPException(422, "Décision attendue : accepter (pour contester, enregistrez un nouvel essai)")
    t.status, t.reviewed_by, t.reviewed_at, t.review_note = "relu", user.id, datetime.now(UTC), body.note.strip()
    for line in t.results:
        r = db.get(Requirement, uuid.UUID(line["requirement_id"]))
        if r is None or r.status == "abandonnee":
            continue
        if line["outcome"] == "non_conforme":
            r.status, r.status_note = "non_conforme", f"ES-{t.number:03d} : {line.get('note') or 'non conforme'}"
        elif line["outcome"] == "conforme" and r.status in ("validee", "non_conforme"):
            r.status, r.status_note = "verifiee", f"ES-{t.number:03d} : conforme"
    audit(db, "test.review", actor=user, target=f"ES-{t.number:03d}", request=request, details={"note": t.review_note})
    db.commit()
    return _test_view(db, t)


@router.post("/tests/{tid}/certify-depth")
def certify_depth(tid: uuid.UUID, body: CertifyIn, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(admins)) -> dict:
    """Profondeur d'emploi du véhicule, au plus égale à la profondeur atteinte dans un essai en caisson relu et
    entièrement conforme."""
    t = _test(db, tid)
    if t.kind != "pression" or t.status != "relu" or t.vehicle_id is None:
        raise HTTPException(422, "Il faut un essai en caisson pressurisé, relu, rattaché à un véhicule")
    if any(x["outcome"] != "conforme" for x in t.results):
        raise HTTPException(422, "Tous les résultats de l'essai doivent être conformes")
    if body.operating_depth_m > (t.max_depth_tested_m or 0):
        raise HTTPException(422, f"La profondeur d'emploi ne peut dépasser la profondeur essayée "
                                 f"({t.max_depth_tested_m:g} m)")
    v = db.get(Vehicle, t.vehicle_id)
    before = v.max_depth_m
    v.max_depth_m = body.operating_depth_m
    audit(db, "vehicle.certify_depth", actor=user, target=v.name, request=request,
          details={"avant": before, "apres": body.operating_depth_m, "essai": f"ES-{t.number:03d}", "note": body.note})
    db.commit()
    return {"vehicle": v.name, "max_depth_m": v.max_depth_m, "test": f"ES-{t.number:03d}"}


# ---------------------------------------------------------------- maintenance

class MaintenanceIn(BaseModel):
    vehicle_id: uuid.UUID
    component_id: uuid.UUID | None = None
    subsystem: str = Field(min_length=2, max_length=40)
    kind: str
    description: str = Field(min_length=10, max_length=5000)
    performed_at: datetime
    performed_by: str = Field(min_length=2, max_length=300)

    @model_validator(mode="after")
    def _v(self):
        _one_of(self.kind, MAINTENANCE_KINDS, "Type")
        if self.performed_at.tzinfo is None:
            raise ValueError("La date doit préciser son fuseau")
        if self.performed_at > datetime.now(UTC):
            raise ValueError("Une intervention ne peut être enregistrée avant d'avoir eu lieu")
        return self


@router.get("/maintenance")
def list_maintenance(vehicle_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                     user: User = Depends(members)) -> list[dict]:
    stmt = select(MaintenanceEntry)
    if vehicle_id:
        stmt = stmt.where(MaintenanceEntry.vehicle_id == vehicle_id)
    out = []
    for e in db.scalars(stmt.order_by(MaintenanceEntry.performed_at.desc()).limit(500)).all():
        v, c = db.get(Vehicle, e.vehicle_id), db.get(Component, e.component_id) if e.component_id else None
        out.append({"id": str(e.id), "vehicle": v.name if v else None, "component": c.name if c else None,
                    "subsystem": e.subsystem, "kind": e.kind, "description": e.description,
                    "performed_at": e.performed_at, "performed_by": e.performed_by,
                    "recorded_by": _name(db, e.recorded_by), "recorded_at": e.recorded_at})
    return out


@router.post("/maintenance", status_code=201)
def add_maintenance(body: MaintenanceIn, db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    if db.get(Vehicle, body.vehicle_id) is None:
        raise HTTPException(404, "Véhicule introuvable")
    if body.component_id and db.get(Component, body.component_id) is None:
        raise HTTPException(404, "Composant introuvable")
    db.add(MaintenanceEntry(**body.model_dump(), recorded_by=user.id))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- avancement

@router.get("/summary")
def summary(db: Session = Depends(get_db), user: User = Depends(members)) -> dict:
    reqs = db.scalars(select(Requirement).where(Requirement.status != "abandonnee")).all()
    tests = db.scalars(select(TestCampaign)).all()
    comps = db.scalars(select(Component)).all()
    by = lambda rows, attr: {k: sum(1 for x in rows if getattr(x, attr) == k) for k in {getattr(x, attr) for x in rows}}  # noqa: E731
    reviewed = [t for t in tests if t.status == "relu"]

    def passed(kind: str) -> list[TestCampaign]:
        return [t for t in reviewed
                if t.kind == kind and t.results and all(x["outcome"] == "conforme" for x in t.results)]

    safety = [r for r in reqs if r.category == "securite"]
    pressure = passed("pression")
    milestones = [
        {"label": "Exigences rédigées et validées par une autre personne",
         "done": bool(reqs) and all(r.status != "proposee" for r in reqs),
         "detail": f"{sum(1 for r in reqs if r.status != 'proposee')} sur {len(reqs)}"},
        {"label": "Exigences de sécurité vérifiées par essai",
         "done": bool(safety) and all(r.status == "verifiee" for r in safety),
         "detail": f"{sum(1 for r in safety if r.status == 'verifiee')} sur {len(safety)}"},
        {"label": "Essai en caisson pressurisé relu et conforme", "done": bool(pressure),
         "detail": f"jusqu'à {max(t.max_depth_tested_m for t in pressure):g} m" if pressure else "aucun"},
        {"label": "Essai en bassin relu et conforme", "done": bool(passed("bassin")),
         "detail": f"{len(passed('bassin'))} essai(s)"},
        {"label": "Essai en mer relu et conforme", "done": bool(passed("mer")),
         "detail": f"{len(passed('mer'))} essai(s)"},
        {"label": "Aucune exigence non conforme en suspens",
         "done": bool(reqs) and not any(r.status == "non_conforme" for r in reqs),
         "detail": f"{sum(1 for r in reqs if r.status == 'non_conforme')} non conforme(s)"},
    ]
    return {"requirements": by(reqs, "status"), "tests": by(tests, "status"), "components": by(comps, "status"),
            "budget": _budget(comps), "milestones": milestones}
