"""Santé du véhicule et laboratoire du prototype (phase 5).
Le véhicule, ses mesures, exigences, composants et essais sont fictifs et n'existent que dans les tests."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import text
from test_phase2 import _user
from test_phase4 import _running_mission, _vehicle

from taxonomia.core.db import SessionLocal


def _report(client, key, *meas, at=None):
    body = {"recorded_at": (at or datetime.now(UTC)).isoformat(), "measurements": list(meas)}
    return client.post("/api/deep/gateway/health", json=body, headers={"X-Vehicle-Key": key})


def test_sante_niveaux_seuils_et_alertes(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    volt = {"subsystem": "energie", "name": "tension batterie", "value": 47.9, "unit": "V"}
    leak = {"subsystem": "etancheite", "name": "fuite compartiment avant", "value": 0, "status": "ok"}
    r = _report(client, key, volt, leak)
    assert r.status_code == 200 and r.json()["alerts"] == 0
    h = client.get(f"/api/deep/vehicles/{vid}/health", headers=auth(tok)).json()
    m = {x["name"]: x for s in h["subsystems"] for x in s["measurements"]}
    assert m["tension batterie"]["level"] is None and "aucun" in m["tension batterie"]["reason"]  # pas de seuil inventé
    assert m["fuite compartiment avant"]["level"] == "ok" and h["overall"] == "ok"
    assert "Propulsion" in h["missing_subsystems"]
    # seuils : justification obligatoire, réservés à l'administrateur
    lim = {"subsystem": "energie", "name": "tension batterie", "unit": "V", "warn_low": 44, "alarm_low": 42,
           "justification": "Fiche technique du pack : coupure à 42 V."}
    assert client.put(f"/api/deep/vehicles/{vid}/health/limits", json={**lim, "justification": "x"},
                      headers=auth(admin)).status_code == 422
    assert client.put(f"/api/deep/vehicles/{vid}/health/limits", json=lim, headers=auth(boss)).status_code == 403
    assert client.put(f"/api/deep/vehicles/{vid}/health/limits", json=lim, headers=auth(admin)).status_code == 200
    r = _report(client, key, {**volt, "value": 43.1}, {**leak, "value": 1, "status": "alarme",
                                                        "text": "capteur d'humidité déclenché"})
    assert r.json()["alerts"] == 2
    _report(client, key, {**volt, "value": 43.0}, {**leak, "value": 1, "status": "alarme"})  # pas de nouvelle alerte
    h = client.get(f"/api/deep/vehicles/{vid}/health", headers=auth(tok)).json()
    assert h["overall"] == "alarme" and len(h["alerts"]) == 2
    m = {x["name"]: x for s in h["subsystems"] for x in s["measurements"]}
    assert m["tension batterie"]["level"] == "attention" and len(m["tension batterie"]["series"]) == 3
    aid = next(a["id"] for a in h["alerts"] if a["level"] == "alarme")
    note = {"note": "Remontée décidée, compartiment inspecté à bord."}
    assert client.post(f"/api/deep/health/alerts/{aid}/ack", json=note, headers=auth(tok)).status_code == 403
    assert client.post(f"/api/deep/health/alerts/{aid}/ack", json=note, headers=auth(boss)).status_code == 201
    assert client.post(f"/api/deep/health/alerts/{aid}/ack", json=note, headers=auth(boss)).status_code == 409
    bad = _report(client, key, {"subsystem": "moteur", "name": "x", "value": 1})
    assert bad.status_code == 422
    old = _report(client, key, volt, at=datetime.now(UTC) - timedelta(hours=1))
    assert old.status_code == 200
    with SessionLocal() as s, pytest.raises(Exception, match="Historique protégé"):
        s.execute(text("DELETE FROM health_alerts"))
        s.commit()


def test_exigences_essais_et_profondeur_certifiee(client, db):
    eng = _user(client, db, "chercheur", "ingenieur@example.org")
    boss = _user(client, db, "chercheur", "chef@example.org")
    admin = _user(client, db, "admin")
    vid = _vehicle(client, admin, status="essais")
    r = client.post("/api/prototype/requirements", json={"category": "profondeur", "verification": "essai",
                    "statement": "Le corps étanche doit résister à la pression de 120 m d'eau.",
                    "source": "Cahier des charges"}, headers=auth(eng)).json()
    rid = r["id"]
    dec = {"decision": "valider", "note": "Exigence claire et mesurable."}
    assert client.post(f"/api/prototype/requirements/{rid}/decision", json=dec, headers=auth(eng)).status_code == 403
    assert client.post(f"/api/prototype/requirements/{rid}/decision", json=dec,
                       headers=auth(boss)).json()["status"] == "validee"
    t = client.post("/api/prototype/tests", json={"title": "Caisson pressurisé", "kind": "pression", "vehicle_id": vid,
                    "procedure": "Montée en pression par paliers de 20 m, maintien 30 min.",
                    "requirement_ids": [rid]}, headers=auth(eng)).json()
    url = f"/api/prototype/tests/{t['id']}"
    res = {"executed_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat(), "conducted_by": "Équipe de test",
           "results": [{"requirement_id": rid, "outcome": "conforme", "measured": "aucune entrée d'eau"}],
           "conclusion": "Étanchéité tenue jusqu'au palier final."}
    assert client.post(f"{url}/results", json=res, headers=auth(eng)).status_code == 422  # profondeur manquante
    future = {**res, "max_depth_tested_m": 150, "executed_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()}
    assert client.post(f"{url}/results", json=future, headers=auth(eng)).status_code == 422
    assert client.post(f"{url}/results", json={**res, "max_depth_tested_m": 150}, headers=auth(eng)).status_code == 200
    cert = {"operating_depth_m": 100, "note": "Coefficient de sécurité de 1,5 retenu."}
    assert client.post(f"{url}/certify-depth", json=cert, headers=auth(admin)).status_code == 422  # pas relu
    acc = {"decision": "accepter", "note": "Courbes de pression et photos vérifiées."}
    assert client.post(f"{url}/review", json=acc, headers=auth(eng)).status_code == 403
    assert client.post(f"{url}/review", json=acc, headers=auth(boss)).json()["status"] == "relu"
    assert client.get("/api/prototype/requirements", headers=auth(eng)).json()[0]["status"] == "verifiee"
    over = {**cert, "operating_depth_m": 200}
    assert client.post(f"{url}/certify-depth", json=over, headers=auth(admin)).status_code == 422
    assert client.post(f"{url}/certify-depth", json=cert, headers=auth(admin)).json()["max_depth_m"] == 100
    s = client.get("/api/prototype/summary", headers=auth(eng)).json()
    ms = {m["label"]: m for m in s["milestones"]}
    assert ms["Essai en caisson pressurisé relu et conforme"]["done"]
    assert not ms["Essai en bassin relu et conforme"]["done"]


def test_nomenclature_budget_et_maintenance(client, db):
    eng = _user(client, db, "chercheur", "ingenieur@example.org")
    admin = _user(client, db, "admin")
    vid = _vehicle(client, admin, status="essais")
    base = {"subsystem": "energie", "name": "Pack de batteries", "quantity": 2}
    r = client.post("/api/prototype/components", json={**base, "unit_cost": 100}, headers=auth(eng))
    assert r.status_code == 422
    ok = {**base, "unit_cost": 1500, "currency": "EUR", "cost_source": "Devis n° 12", "status": "commande"}
    assert client.post("/api/prototype/components", json=ok, headers=auth(eng)).status_code == 201
    client.post("/api/prototype/components", json={**base, "name": "Câble", "unit_cost": 20000, "currency": "XOF",
                "cost_source": "Facture n° 7", "status": "devis"}, headers=auth(eng))
    client.post("/api/prototype/components", json={**base, "name": "Caméra"}, headers=auth(eng))
    b = client.get("/api/prototype/components", headers=auth(eng)).json()["budget"]
    cur = {x["currency"]: x for x in b["by_currency"]}
    assert cur["EUR"]["engage"] == 3000 and cur["XOF"]["prevu"] == 40000 and b["unpriced"] == 1
    m = {"vehicle_id": vid, "subsystem": "propulsion", "kind": "inspection",
         "description": "Joints des propulseurs inspectés après essai.", "performed_at": datetime.now(UTC).isoformat(),
         "performed_by": "Équipe de test"}
    assert client.post("/api/prototype/maintenance", json=m, headers=auth(eng)).status_code == 201
    assert client.get("/api/prototype/maintenance", headers=auth(eng)).json()[0]["kind"] == "inspection"
