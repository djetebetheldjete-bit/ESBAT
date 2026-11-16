"""Assemblage d'un dossier de l'Evidence Vault : tout ce qui est enregistré, rien de plus.

`assemble()` produit la vue complète d'un dossier (observations, fichiers originaux et empreintes,
séquences, analyses, hypothèses et résultats, chercheurs, validations, références, historique).
`content_hash()` en donne l'empreinte, qui permet de savoir si un rapport relu a changé depuis.
"""

import hashlib
import json
import uuid

from geoalchemy2.shape import to_shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from taxonomia.modules.accounts.models import User
from taxonomia.modules.files.models import StoredFile
from taxonomia.modules.genetics.sequences import quality
from taxonomia.modules.observations.models import Observation, ObservationEvent, RadarCandidate
from taxonomia.modules.runs.models import Run
from taxonomia.modules.taxonomy.models import Taxon
from taxonomia.modules.vault.models import BibReference, Dossier, DossierEvent, Hypothesis, HypothesisResult

RUN_KINDS = {"multisense.analysis": "Analyse Multi-Sense", "evolution.tree": "Arbre de distances",
             "difference.comparison": "Comparaison d'espèces"}


def _name(db: Session, uid) -> str | None:
    u = db.get(User, uid) if uid else None
    return u.full_name if u else None


def _observation(db: Session, oid: str) -> dict | None:
    o = db.get(Observation, uuid.UUID(oid))
    if o is None:
        return None
    pt = to_shape(o.geom) if o.geom is not None else None
    files = db.scalars(select(StoredFile).where(StoredFile.id.in_([uuid.UUID(f) for f in o.file_ids or []]))).all()
    radar = db.scalar(select(RadarCandidate).where(RadarCandidate.observation_id == o.id))
    proposed = db.get(Taxon, o.proposed_taxon_id) if o.proposed_taxon_id else None
    identified = db.get(Taxon, o.identified_taxon_id) if o.identified_taxon_id else None
    return {
        "id": str(o.id), "ref": f"OBS-{o.number:04d}", "title": o.title, "status": o.status,
        "observed_on": o.observed_on.isoformat() if o.observed_on else None,
        "latitude": pt.y if pt else None, "longitude": pt.x if pt else None, "depth_m": o.depth_m,
        "temperature_c": o.temperature_c, "salinity_psu": o.salinity_psu, "habitat": o.habitat,
        "description": o.description, "morphology": o.morphology,
        "sequence": ({"marker": o.sequence_marker, "length": len(o.sequence), "sequence": o.sequence,
                      "quality": quality(o.sequence)} if o.sequence else None),
        "files": [{"id": str(f.id), "name": f.original_name, "kind": f.kind, "size": f.size, "sha256": f.sha256}
                  for f in files],
        "proposed": proposed.scientific_name if proposed else None,
        "identified": ({"name": identified.scientific_name, "by": _name(db, o.identified_by),
                        "note": o.identification_note} if identified else None),
        "radar": ({"ref": f"RAD-{radar.number:04d}", "level": radar.level, "reasons": radar.reasons,
                   "level_reason": radar.level_reason, "checks": radar.checks,
                   "review": ({"status": radar.review_status, "note": radar.review_note,
                               "by": _name(db, radar.reviewed_by),
                               "at": radar.reviewed_at.isoformat() if radar.reviewed_at else None}
                              if radar.review_status else None)} if radar else None),
        "last_analysis_run_id": str(o.last_analysis_run_id) if o.last_analysis_run_id else None,
        "created_by": _name(db, o.created_by),
    }


def _run_summary(r: Run) -> dict:
    res = (r.outputs or {}).get("results") or {}
    out = {"run_id": str(r.id), "kind": r.kind, "label": RUN_KINDS.get(r.kind, r.kind), "title": r.title,
           "status": r.status, "started_at": r.started_at.isoformat() if r.started_at else None,
           "code_version": r.code_version, "inputs": len(r.inputs or [])}
    if r.kind == "multisense.analysis":
        out["verdict"] = res.get("verdict")
        out["candidates"] = [{"name": c["name"], "level": c["level"]} for c in res.get("candidates", [])]
    elif r.kind == "evolution.tree":
        out["findings"] = res.get("findings", [])
        out["leaves"] = res.get("leaves")
        out["newick"] = res.get("newick")
    elif r.kind == "difference.comparison":
        g = res.get("genetics") or {}
        out["verdict"] = g.get("verdict") or g.get("detail")
        out["taxa"] = [res.get("taxa", {}).get(k, {}).get("name") for k in ("a", "b")]
    return out


def assemble(db: Session, d: Dossier) -> dict:
    observations = [x for x in (_observation(db, oid) for oid in d.observation_ids or []) if x]
    run_ids = list(dict.fromkeys([*(d.run_ids or []), *[o["last_analysis_run_id"] for o in observations
                                                          if o["last_analysis_run_id"]]]))
    runs = [r for r in (db.get(Run, uuid.UUID(rid)) for rid in run_ids) if r]
    hyps = db.scalars(select(Hypothesis).where(Hypothesis.dossier_id == d.id).order_by(Hypothesis.rank)).all()
    hyp_out = []
    for h in hyps:
        results = db.scalars(select(HypothesisResult).where(HypothesisResult.hypothesis_id == h.id)
                             .order_by(HypothesisResult.recorded_at)).all()
        hyp_out.append({"id": str(h.id), "ref": f"H{h.rank}", "kind": h.kind, "statement": h.statement,
                        "status": h.status, "status_note": h.status_note, "evidence_for": h.evidence_for,
                        "evidence_against": h.evidence_against, "missing": h.missing, "analyses": h.analyses,
                        "protocol": h.protocol, "generated_from": h.generated_from,
                        "results": [{"outcome": r.outcome, "text": r.text, "by": _name(db, r.recorded_by),
                                     "at": r.recorded_at.isoformat(), "run_id": str(r.run_id) if r.run_id else None,
                                     "file_id": str(r.file_id) if r.file_id else None} for r in results]})
    refs = db.scalars(select(BibReference).where(BibReference.dossier_id == d.id).order_by(BibReference.added_at)).all()
    events = db.scalars(select(DossierEvent).where(DossierEvent.dossier_id == d.id).order_by(DossierEvent.at)).all()
    obs_events = db.scalars(select(ObservationEvent).where(ObservationEvent.observation_id.in_(
        [uuid.UUID(o["id"]) for o in observations])).order_by(ObservationEvent.at)).all() if observations else []
    people = {}
    for e in [*events, *obs_events]:
        if e.actor_id:
            people[str(e.actor_id)] = _name(db, e.actor_id)
    validations = []
    for o in observations:
        if o["identified"]:
            validations.append({"type": "Identification", "subject": o["ref"], "by": o["identified"]["by"],
                                "detail": f"{o['identified']['name']} : {o['identified']['note']}"})
        if o["radar"] and o["radar"]["review"]:
            rv = o["radar"]["review"]
            validations.append({"type": "Relecture du radar", "subject": o["radar"]["ref"], "by": rv["by"],
                                "detail": f"{rv['status']} : {rv['note']}"})
    taxon = db.get(Taxon, d.taxon_id) if d.taxon_id else None
    return {
        "id": str(d.id), "ref": f"VLT-{d.number:04d}", "title": d.title, "summary": d.summary, "status": d.status,
        "taxon": {"id": str(taxon.id), "name": taxon.scientific_name} if taxon else None,
        "created_by": _name(db, d.created_by), "created_at": d.created_at.isoformat(),
        "observations": observations, "analyses": [_run_summary(r) for r in runs], "hypotheses": hyp_out,
        "references": [{"id": str(r.id), "citation": r.citation, "doi": r.doi, "url": r.url,
                        "by": _name(db, r.added_by)} for r in refs],
        "researchers": sorted(p for p in people.values() if p),
        "validations": validations,
        "history": [{"action": e.action, "by": _name(db, e.actor_id), "at": e.at.isoformat(), "details": e.details}
                    for e in events],
    }


def content_hash(view: dict) -> str:
    """Empreinte du contenu scientifique (sans l'historique, la liste des personnes qui en découle, ni la relecture)."""
    body = {k: v for k, v in view.items() if k not in ("history", "report", "researchers")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def report_state(db: Session, d: Dossier, view: dict) -> dict:
    h = content_hash(view)
    if not d.report_reviewed_hash:
        return {"reviewed": False, "label": "Brouillon : non relu", "hash": h}
    if d.report_reviewed_hash != h:
        return {"reviewed": False, "label": "Modifié depuis la relecture : nouvelle relecture nécessaire", "hash": h,
                "reviewed_by": _name(db, d.report_reviewed_by), "reviewed_at": d.report_reviewed_at.isoformat()}
    return {"reviewed": True, "label": f"Relu par {_name(db, d.report_reviewed_by)}", "hash": h,
            "reviewed_by": _name(db, d.report_reviewed_by), "reviewed_at": d.report_reviewed_at.isoformat()}
