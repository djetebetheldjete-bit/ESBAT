"""Préparation d'une mission à partir des données réellement enregistrées dans la plateforme.

Le planificateur ne prédit rien : il compte ce que contient le catalogue dans la zone (occurrences OBIS et
GBIF importées, observations, dossiers du radar), repère les cellules sans aucune occurrence publiée,
confronte la plage de profondeurs aux profondeurs publiées des espèces ciblées et aux capacités déclarées du
véhicule, et vérifie les points de passage. Ce qui n'est pas connecté (bathymétrie, météo, trafic) est
signalé comme manquant.
"""

import math
import uuid

from geoalchemy2.shape import to_shape
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from taxonomia.modules.deep.models import Vehicle
from taxonomia.modules.missions.models import Mission
from taxonomia.modules.observations.models import Observation, RadarCandidate
from taxonomia.modules.runs.service import RunRecorder
from taxonomia.modules.taxonomy.models import Occurrence, Taxon

CELL_SIZES = (0.1, 0.25, 0.5, 1.0, 2.0, 5.0)
MAX_CELLS = 400
METHOD = ("Comptage des occurrences du catalogue contenues dans la zone (PostGIS, ST_Within), grille régulière "
          "pour repérer les cellules sans occurrence, comparaison d'intervalles de profondeurs.")
LIMITS = [
    "Le catalogue ne contient que les espèces et occurrences importées : une cellule vide signale un manque de "
    "données publiées dans la plateforme, pas une absence d'organismes.",
    "Les profondeurs publiées des occurrences sont souvent manquantes ou approximatives.",
    "Aucune bathymétrie n'est connectée : la profondeur du fond dans la zone est inconnue de la plateforme.",
    "La météo, l'état de la mer et le trafic maritime ne sont pas connectés : ils relèvent des contrôles signés.",
]


def bbox(m: Mission) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = to_shape(m.area).bounds
    return minx, miny, maxx, maxy


def _cell(minx: float, miny: float, maxx: float, maxy: float) -> float:
    for c in CELL_SIZES:
        if math.ceil((maxx - minx) / c) * math.ceil((maxy - miny) / c) <= MAX_CELLS:
            return c
    return CELL_SIZES[-1]


def waypoint_problems(m: Mission, vehicle: Vehicle | None) -> list[dict]:
    minx, miny, maxx, maxy = bbox(m)
    out = []
    for i, w in enumerate(m.waypoints or [], start=1):
        p = []
        if not (minx <= w["lon"] <= maxx and miny <= w["lat"] <= maxy):
            p.append("hors de la zone de la mission")
        if not (m.min_depth_m <= w["depth_m"] <= m.max_depth_m):
            p.append("profondeur hors de la plage de la mission")
        if vehicle and vehicle.max_depth_m is not None and w["depth_m"] > vehicle.max_depth_m:
            p.append(f"plus profond que la profondeur certifiée du véhicule ({vehicle.max_depth_m:g} m)")
        if w["action"] == "prelevement":
            p.append("prélèvement : exigera une double autorisation humaine au moment de l'exécution")
        out.append({"index": i, "problems": p})
    return out


def analyze(db: Session, rec: RunRecorder, m: Mission) -> dict:
    area = func.ST_GeomFromText(to_shape(m.area).wkt, 4326)
    minx, miny, maxx, maxy = bbox(m)
    inside = func.ST_Within(Occurrence.geom, area)
    rec.add_input(f"mission:{m.id}", nature="parametres", extra={"bbox": [minx, miny, maxx, maxy],
                                                                  "profondeurs": [m.min_depth_m, m.max_depth_m]})
    km2 = db.scalar(select(func.ST_Area(func.Geography(area))))
    total = db.scalar(select(func.count(Occurrence.id)).where(inside)) or 0
    stats = db.execute(select(func.count(func.distinct(Occurrence.taxon_id)), func.count(func.distinct(
        Occurrence.dataset_id)), func.min(Occurrence.year), func.max(Occurrence.year), func.min(Occurrence.min_depth_m),
        func.max(Occurrence.max_depth_m)).where(inside)).one()
    rec.log(f"{total} occurrence(s) du catalogue dans la zone.")
    top = db.execute(select(Taxon.scientific_name, Taxon.sensitive, func.count(Occurrence.id)).join(
        Taxon, Taxon.id == Occurrence.taxon_id).where(inside).group_by(Taxon.id).order_by(
        func.count(Occurrence.id).desc()).limit(25)).all()

    cell = _cell(minx, miny, maxx, maxy)
    gx = func.floor((func.ST_X(Occurrence.geom) - minx) / cell)
    gy = func.floor((func.ST_Y(Occurrence.geom) - miny) / cell)
    filled = {(int(x), int(y)) for x, y in db.execute(select(gx, gy).where(inside).group_by(gx, gy)).all()}
    nx, ny = math.ceil((maxx - minx) / cell - 1e-9), math.ceil((maxy - miny) / cell - 1e-9)
    empty = [{"lon": round(minx + i * cell, 6), "lat": round(miny + j * cell, 6)}
             for i in range(nx) for j in range(ny) if (i, j) not in filled]

    targets = []
    for tid in m.target_taxon_ids or []:
        t = db.get(Taxon, uuid.UUID(tid))
        if t is None:
            continue
        n_in = db.scalar(select(func.count(Occurrence.id)).where(and_(inside, Occurrence.taxon_id == t.id))) or 0
        n_all = db.scalar(select(func.count(Occurrence.id)).where(Occurrence.taxon_id == t.id)) or 0
        dmin, dmax, ylast = db.execute(select(func.min(Occurrence.min_depth_m), func.max(Occurrence.max_depth_m),
                                              func.max(Occurrence.year)).where(Occurrence.taxon_id == t.id)).one()
        overlap = None if dmin is None or dmax is None else not (dmax < m.min_depth_m or dmin > m.max_depth_m)
        if n_all == 0:
            note = "Aucune occurrence importée pour ce taxon : importez-les depuis sa fiche avant de conclure."
        elif n_in == 0:
            note = "Aucune occurrence publiée dans la zone parmi celles importées."
        elif overlap is False:
            note = "Les profondeurs publiées ne recoupent pas la plage de la mission."
        else:
            note = None
        targets.append({"taxon_id": tid, "name": t.scientific_name, "sensitive": t.sensitive, "in_area": n_in,
                        "imported": n_all, "depth_min_m": dmin, "depth_max_m": dmax, "depth_overlap": overlap,
                        "last_year": ylast, "note": note})

    obs_rows = db.execute(select(Observation, RadarCandidate.level, RadarCandidate.number).outerjoin(
        RadarCandidate, RadarCandidate.observation_id == Observation.id).where(
        func.ST_Within(Observation.geom, area))).all()
    obs_ids = set(m.target_observation_ids or [])
    observations = [{"id": str(o.id), "ref": f"OBS-{o.number:04d}", "title": o.title, "depth_m": o.depth_m,
                     "radar": f"RAD-{num:04d} ({lvl})" if lvl else None, "targeted": str(o.id) in obs_ids}
                    for o, lvl, num in obs_rows]
    outside_targets = [oid for oid in obs_ids if oid not in {o["id"] for o in observations}]

    vehicle = db.get(Vehicle, m.vehicle_id) if m.vehicle_id else None
    vstate = None
    if vehicle:
        problems = []
        if vehicle.status not in ("essais", "operationnel"):
            problems.append(f"véhicule au statut « {vehicle.status} » : il ne peut pas plonger")
        if vehicle.max_depth_m is None:
            problems.append("profondeur certifiée du véhicule non renseignée")
        elif vehicle.max_depth_m < m.max_depth_m:
            problems.append(f"profondeur certifiée ({vehicle.max_depth_m:g} m) inférieure à la profondeur maximale "
                            f"de la mission ({m.max_depth_m:g} m)")
        vstate = {"name": vehicle.name, "status": vehicle.status, "max_depth_m": vehicle.max_depth_m,
                  "problems": problems}
    wps = waypoint_problems(m, vehicle)

    findings = []
    if total == 0:
        findings.append("Le catalogue ne contient aucune occurrence dans cette zone : importez les espèces et "
                        "occurrences de la région, ou considérez la zone comme inexplorée dans la plateforme.")
    else:
        findings.append(f"{total} occurrence(s) de {stats[0]} taxon(s), issues de {stats[1]} jeu(x) de données.")
    if empty:
        cell_fr = str(cell).replace(".", ",")
        findings.append(f"{len(empty)} cellule(s) de {cell_fr}° sur {nx * ny} sans aucune occurrence dans le "
                        "catalogue : candidates pour un effort d'observation.")
    for t in targets:
        if t["note"]:
            findings.append(f"{t['name']} : {t['note']}")
    if outside_targets:
        findings.append(f"{len(outside_targets)} observation(s) ciblée(s) hors de la zone.")
    if vehicle is None:
        findings.append("Aucun véhicule affecté : la mission peut être préparée et approuvée, pas exécutée.")
    elif vstate["problems"]:
        findings.extend(f"Véhicule : {p}." for p in vstate["problems"])
    bad = [w for w in wps if any(not p.startswith("prélèvement") for p in w["problems"])]
    if bad:
        findings.append(f"{len(bad)} point(s) de passage à corriger.")
    if not m.waypoints:
        findings.append("Aucun point de passage défini.")

    return {
        "area": {"bbox": [minx, miny, maxx, maxy], "km2": round(km2 / 1e6, 1) if km2 else None},
        "occurrences": {"total": total, "taxa": stats[0], "datasets": stats[1], "year_min": stats[2],
                        "year_max": stats[3], "depth_min_m": stats[4], "depth_max_m": stats[5]},
        "top_taxa": [{"name": n, "sensitive": s, "count": c} for n, s, c in top],
        "gaps": {"cell_degrees": cell, "cells_total": nx * ny, "cells_empty": len(empty), "empty": empty},
        "targets": targets, "observations": observations, "targets_outside": outside_targets,
        "vehicle": vstate, "waypoints": wps, "findings": findings,
        "missing": ["Bathymétrie de la zone (par exemple GEBCO) : non connectée.",
                    "Météo et état de la mer : non connectés.",
                    "Aires marines protégées et zones réglementées : non connectées, à vérifier dans les contrôles."],
        "method": METHOD, "limits": LIMITS,
    }
