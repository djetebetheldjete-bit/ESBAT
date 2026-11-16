"""Phase 4 : Ocean Mission Planner, passerelle TAXONOMIA DEEP, échantillons.
Le véhicule et les taxons utilisés ici sont fictifs et n'existent que dans les tests."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth
from sqlalchemy import text
from test_phase2 import _observe, _setup, _user

from taxonomia.core.db import SessionLocal

BOX = {"lat_min": 4.5, "lat_max": 5.5, "lon_min": -4.5, "lon_max": -3.5}


def _vehicle(client, admin, **kw):
    body = {"name": "Véhicule de test", "status": "en_conception", **kw}
    r = client.post("/api/deep/vehicles", json=body, headers=auth(admin))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _mission(client, tok, taxon=None, vehicle=None, **kw):
    body = {"title": "Récif de test", "objective": "Inventorier la zone et prélever de l'eau pour l'ADN.", **BOX,
            "min_depth_m": 5, "max_depth_m": 60, "target_taxon_ids": [taxon] if taxon else [],
            "vehicle_id": vehicle,
            "waypoints": [{"lat": 5.1, "lon": -3.9, "depth_m": 15, "action": "observation"},
                          {"lat": 5.2, "lon": -3.8, "depth_m": 20, "action": "prelevement"}], **kw}
    r = client.post("/api/missions", json=body, headers=auth(tok))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _running_mission(client, db):
    tok, a, b = _setup(client, db)  # taxonomiste, auteur de la mission
    admin = _user(client, db, "admin")
    boss = _user(client, db, "chercheur", "chef@example.org")
    vid = _vehicle(client, admin, status="essais", max_depth_m=300)
    key = client.post(f"/api/deep/vehicles/{vid}/key", headers=auth(admin)).json()["key"]
    mid = _mission(client, tok, a, vid)
    client.post(f"/api/missions/{mid}/analyze", headers=auth(tok))
    client.post(f"/api/missions/{mid}/submit", headers=auth(tok))
    client.post(f"/api/missions/{mid}/review", json={"decision": "approuver", "note": "Plan cohérent et justifié."},
                headers=auth(boss))
    checks = client.get("/api/missions/checks").json()
    for c in checks:
        r = client.post(f"/api/missions/{mid}/checks", json={"key": c["key"], "note": "Vérifié avec l'équipe."},
                        headers=auth(boss))
        assert r.status_code == 201, r.text
    assert client.post(f"/api/missions/{mid}/ready", headers=auth(boss)).status_code == 200
    assert client.post(f"/api/missions/{mid}/start", headers=auth(boss)).status_code == 200
    return tok, admin, boss, vid, key, mid


def test_preparation_de_mission_sur_donnees_du_catalogue(client, db):
    tok, a, b = _setup(client, db)
    obs = _observe(client, tok)
    mid = _mission(client, tok, a, target_observation_ids=[obs])
    m = client.post(f"/api/missions/{mid}/analyze", headers=auth(tok)).json()
    res = m["analysis"]["results"]
    assert res["occurrences"]["total"] == 22 and res["occurrences"]["depth_max_m"] == 20
    assert res["gaps"]["cell_degrees"] == 0.1 and res["gaps"]["cells_total"] == 100
    assert 0 < res["gaps"]["cells_empty"] < 100
    t = res["targets"][0]
    assert t["name"] == "Testus exemplaris" and t["in_area"] == 22 and t["depth_overlap"] is True
    assert res["observations"][0]["targeted"] and res["vehicle"] is None
    assert any("Aucun véhicule" in f for f in res["findings"])
    assert any("Bathymétrie" in x for x in res["missing"])
    assert "double autorisation" in m["waypoint_checks"][1]["problems"][0]
    # toute modification annule l'analyse
    body = {"title": "Récif de test", "objective": "Objectif modifié pour vérifier.", **BOX, "min_depth_m": 5,
            "max_depth_m": 60, "waypoints": [{"lat": 9, "lon": 9, "depth_m": 100, "action": "transit"}]}
    m = client.put(f"/api/missions/{mid}", json=body, headers=auth(tok)).json()
    assert m["analysis"] is None
    assert set(m["waypoint_checks"][0]["problems"]) >= {"hors de la zone de la mission",
                                                        "profondeur hors de la plage de la mission"}
    assert client.post(f"/api/missions/{mid}/submit", headers=auth(tok)).status_code == 422
    bad = client.post("/api/missions", json={**body, "lat_min": 6}, headers=auth(tok))
    assert bad.status_code == 422
    vis = _user(client, db, "visiteur")
    assert client.get("/api/missions", headers=auth(vis)).status_code == 403


def test_circuit_d_approbation_et_controles(client, db):
    tok, a, b = _setup(client, db)
    admin = _user(client, db, "admin")
    vid = _vehicle(client, admin)
    mid = _mission(client, tok, a, vid)
    client.post(f"/api/missions/{mid}/analyze", headers=auth(tok))
    assert client.post(f"/api/missions/{mid}/submit", headers=auth(tok)).json()["status"] == "soumise"
    note = {"decision": "approuver", "note": "Plan cohérent et justifié."}
    etu = _user(client, db, "etudiant")
    assert client.post(f"/api/missions/{mid}/review", json=note, headers=auth(etu)).status_code == 403
    boss = _user(client, db, "chercheur", "chef@example.org")
    assert client.post(f"/api/missions/{mid}/review", json=note, headers=auth(boss)).json()["status"] == "approuvee"
    # un contrôle de sécurité n'est jamais signé par l'auteur de la mission
    r = client.post(f"/api/missions/{mid}/checks", json={"key": "securite", "note": "Largage du lest testé."},
                    headers=auth(tok))
    assert r.status_code == 403
    r = client.post(f"/api/missions/{mid}/checks", json={"key": "meteo", "note": "Bulletin consulté ce matin."},
                    headers=auth(tok))
    assert r.status_code == 201
    r = client.post(f"/api/missions/{mid}/ready", headers=auth(boss))
    assert r.status_code == 422
    problems = r.json()["detail"]["problems"]
    assert any("securite" in p or "Système de sécurité" in p for p in problems)
    assert any("en_conception" in p for p in problems) and any("clé" in p for p in problems)
    hist = [h["action"] for h in client.get(f"/api/missions/{mid}", headers=auth(tok)).json()["history"]]
    assert hist == ["creation", "analyse", "soumission", "approbation", "controle"]


def test_passerelle_telemetrie_sans_gps_sous_l_eau(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    now = datetime.now(UTC)
    msgs = [
        {"recorded_at": now.isoformat(), "depth_m": 45.0, "lat": 5.1, "lon": -3.9, "position_source": "gnss_surface"},
        {"recorded_at": now.isoformat(), "depth_m": 45.0, "lat": 5.1, "lon": -3.9, "position_source": "usbl",
         "position_uncertainty_m": 8.5, "temperature_c": 24.1, "battery_pct": 81},
        {"recorded_at": now.isoformat(), "depth_m": 46.0, "lat": 5.1, "lon": -3.9, "position_source": "inertielle_dvl"},
        {"recorded_at": (now + timedelta(hours=2)).isoformat(), "depth_m": 1.0},
        {"recorded_at": now.isoformat(), "depth_m": 0.3, "lat": 5.1, "lon": -3.9, "position_source": "gnss_surface"},
    ]
    assert client.post("/api/deep/gateway/telemetry", json={"messages": msgs}).status_code == 401
    r = client.post("/api/deep/gateway/telemetry", json={"messages": msgs}, headers={"X-Vehicle-Key": key}).json()
    assert r["accepted"] == 2 and r["mission"].startswith("MIS-")
    reasons = {x["index"]: x["reason"] for x in r["rejected"]}
    assert "GNSS" in reasons[0] and "incertitude" in reasons[2] and "futur" in reasons[3]
    tel = client.get(f"/api/deep/telemetry?vehicle_id={vid}", headers=auth(tok)).json()["items"]
    assert {t["position_source"] for t in tel} == {"usbl", "gnss_surface"}
    with SessionLocal() as s, pytest.raises(Exception, match="Historique protégé"):
        s.execute(text("UPDATE telemetry SET depth_m = 0"))
        s.commit()


def test_commandes_double_autorisation_pour_les_actionneurs(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    gw = {"X-Vehicle-Key": key}
    body = {"vehicle_id": vid, "kind": "filtrer_eau", "params": {"volume_l": 5, "filtre": 1},
            "reason": "Prélèvement d'ADN environnemental au point 2."}
    assert client.post("/api/deep/commands", json=body, headers=auth(tok)).status_code == 403  # taxonomiste
    c = client.post("/api/deep/commands", json=body, headers=auth(boss)).json()
    assert c["status"] == "en_attente_autorisation" and c["safety_class"] == "actionneur"
    assert client.get("/api/deep/gateway/commands", headers=gw).json()["commands"] == []  # pas encore autorisée
    assert client.post(f"/api/deep/commands/{c['id']}/authorize", headers=auth(boss)).status_code == 403
    r = client.post(f"/api/deep/commands/{c['id']}/authorize", headers=auth(admin))
    assert r.status_code == 200 and r.json()["status"] == "autorisee"
    pulled = client.get("/api/deep/gateway/commands", headers=gw).json()["commands"]
    assert [p["kind"] for p in pulled] == ["filtrer_eau"] and pulled[0]["params"]["volume_l"] == 5.0
    assert client.get("/api/deep/gateway/commands", headers=gw).json()["commands"] == []  # relevée une seule fois
    r = client.post(f"/api/deep/gateway/commands/{c['id']}/answer", json={"outcome": "refusee_par_vehicule",
                    "response": "Turbidité trop forte, filtre colmaté."}, headers=gw)
    assert r.status_code == 200
    v = client.get("/api/deep/commands", headers=auth(tok)).json()[0]
    assert v["status"] == "refusee_par_vehicule" and [h["action"] for h in v["history"]] == [
        "demande", "autorisation", "releve", "refusee_par_vehicule"]
    # paramètres contrôlés, point de passage existant
    bad = {**body, "kind": "aller_au_point", "params": {"point": 9}}
    assert client.post("/api/deep/commands", json=bad, headers=auth(boss)).status_code == 422
    bad = {**body, "params": {"volume_l": 500, "filtre": 1}}
    assert client.post("/api/deep/commands", json=bad, headers=auth(boss)).status_code == 422
    # sans mission en cours : information seulement
    client.post(f"/api/missions/{mid}/finish", json={"note": "Mission terminée, retour au port."}, headers=auth(boss))
    nav = {**body, "kind": "remonter", "params": {}}
    assert client.post("/api/deep/commands", json=nav, headers=auth(boss)).status_code == 409
    info = client.post("/api/deep/commands", json={**nav, "kind": "etat"}, headers=auth(boss))
    assert info.status_code == 201 and info.json()["status"] == "autorisee"


def test_echantillons_et_chaine_de_conservation(client, db):
    tok, a, b = _setup(client, db, occurrences=False)
    t0 = datetime.now(UTC) - timedelta(days=2)
    body = {"label": "TX-TEST-0001", "kind": "adne_filtre", "collected_at": t0.isoformat(), "lat": 5.1, "lon": -3.9,
            "position_source": "gnss_surface", "depth_m": 20, "collector": "Équipe de test",
            "preservation": "éthanol 96 %", "volume_ml": 2000, "holder": "Équipe de test", "location": "Navire"}
    r = client.post("/api/deep/samples", json=body, headers=auth(tok))
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["ref"].startswith("SMP-") and s["custody"][0]["action"] == "collecte"
    assert client.post("/api/deep/samples", json=body, headers=auth(tok)).status_code == 409
    assert client.post("/api/deep/samples", json={**body, "label": "x2", "position_source": "aucune"},
                       headers=auth(tok)).status_code == 422
    url = f"/api/deep/samples/{s['id']}/custody"
    step = {"action": "reception_laboratoire", "holder": "Laboratoire de test",
            "occurred_at": (t0 + timedelta(days=1)).isoformat()}
    assert client.post(url, json=step, headers=auth(tok)).status_code == 201
    early = {**step, "action": "analyse", "occurred_at": t0.isoformat()}
    assert client.post(url, json=early, headers=auth(tok)).status_code == 422
    end = {**step, "action": "destruction", "occurred_at": (t0 + timedelta(days=1, hours=1)).isoformat()}
    assert client.post(url, json=end, headers=auth(tok)).json()["destroyed"] is True
    assert client.post(url, json={**step, "action": "analyse", "occurred_at": datetime.now(UTC).isoformat()},
                       headers=auth(tok)).status_code == 409
    assert client.get("/api/dashboard/summary").json()["indicators"]["samples"]["value"] == 1
