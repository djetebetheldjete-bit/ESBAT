"""Poste de pilotage : caméras déclarées, médias transmis, commandes de capteurs, état de liaison.
Le véhicule, ses caméras et l'image utilisés ici sont fictifs et n'existent que dans les tests."""

import io
from datetime import UTC, datetime

from conftest import auth
from test_phase4 import _running_mission

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x8e\xb2\x9b\x00\x00\x00\x00IEND\xaeB`\x82")
CAMS = {"cameras": [
    {"key": "avant", "label": "Caméra avant", "position": "avant", "protocol": "hls",
     "url": "https://navire.example.org/flux/avant.m3u8"},
    {"key": "bras", "label": "Caméra du bras", "position": "bras", "protocol": "aucun"},
]}


def test_cameras_declarees_et_commandes_de_capteurs(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    bad = {"cameras": [{**CAMS["cameras"][0], "url": "http://navire.example.org/flux.m3u8"}]}
    assert client.put(f"/api/deep/vehicles/{vid}/cameras", json=bad, headers=auth(admin)).status_code == 422
    assert client.put(f"/api/deep/vehicles/{vid}/cameras", json=CAMS, headers=auth(boss)).status_code == 403
    r = client.put(f"/api/deep/vehicles/{vid}/cameras", json=CAMS, headers=auth(admin))
    assert r.status_code == 200 and r.json()["cameras"][1]["url"] is None
    photo = {"vehicle_id": vid, "kind": "prendre_photo", "params": {"camera": 1}, "reason": "Photo du tombant nord."}
    c = client.post("/api/deep/commands", json=photo, headers=auth(boss)).json()
    assert c["safety_class"] == "capteur" and c["status"] == "autorisee"
    r = client.post("/api/deep/commands", json={**photo, "params": {"camera": 3}}, headers=auth(boss))
    assert r.status_code == 422  # caméra non déclarée
    live = client.get(f"/api/deep/vehicles/{vid}/live", headers=auth(tok)).json()
    assert live["link"] == "jamais" and live["telemetry"] is None and live["pending_commands"] == 1
    assert live["mission"]["ref"].startswith("MIS-") and live["vehicle"]["cameras"][0]["protocol"] == "hls"


def test_media_transmis_par_le_vehicule(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    client.put(f"/api/deep/vehicles/{vid}/cameras", json=CAMS, headers=auth(admin))
    gw = {"X-Vehicle-Key": key}
    now = datetime.now(UTC).isoformat()
    files = {"file": ("photo.png", io.BytesIO(PNG), "image/png")}
    # position GNSS en profondeur : refusée comme pour la télémétrie
    r = client.post("/api/deep/gateway/media", files=files, headers=gw,
                    data={"recorded_at": now, "camera_key": "avant", "depth_m": "30", "lat": "5.1", "lon": "-3.9",
                          "position_source": "gnss_surface"})
    assert r.status_code == 422 and "GNSS" in r.text
    files = {"file": ("photo.png", io.BytesIO(PNG), "image/png")}
    r = client.post("/api/deep/gateway/media", files=files, headers=gw,
                    data={"recorded_at": now, "camera_key": "inconnue"})
    assert r.status_code == 422
    files = {"file": ("photo.png", io.BytesIO(PNG), "image/png")}
    r = client.post("/api/deep/gateway/media", files=files, headers=gw,
                    data={"recorded_at": now, "camera_key": "avant", "depth_m": "30", "lat": "5.1", "lon": "-3.9",
                          "position_source": "usbl", "position_uncertainty_m": "6"})
    assert r.status_code == 201, r.text
    files = {"file": ("notes.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")}
    assert client.post("/api/deep/gateway/media", files=files, headers=gw,
                       data={"recorded_at": now}).status_code == 415
    media = client.get(f"/api/deep/media?vehicle_id={vid}", headers=auth(tok)).json()
    assert len(media) == 1 and media[0]["kind"] == "image" and media[0]["mission_id"] == mid
    assert client.get(f"/api/files/{media[0]['file_id']}/download", headers=auth(tok)).content == PNG
    assert client.get(f"/api/deep/vehicles/{vid}/live", headers=auth(tok)).json()["link"] == "connecte"


def test_deux_bras_robotises(client, db):
    tok, admin, boss, vid, key, mid = _running_mission(client, db)
    body = {"vehicle_id": vid, "kind": "deployer_bras", "params": {"bras": 1}, "reason": "Déployer le bras gauche."}
    r = client.post("/api/deep/commands", json=body, headers=auth(boss))
    assert r.status_code == 422 and "0 bras" in r.text  # aucun bras déclaré
    v = client.get("/api/deep/vehicles", headers=auth(admin)).json()[0]
    upd = {k: v[k] for k in ("name", "status", "max_depth_m", "endurance_h", "sensors", "navigation", "notes")}
    r = client.put(f"/api/deep/vehicles/{vid}", json={**upd, "arms": 2, "tethered": True}, headers=auth(admin))
    assert r.status_code == 200 and r.json()["arms"] == 2 and r.json()["tethered"] is True
    r = client.post("/api/deep/commands", json=body, headers=auth(boss))
    assert r.json()["status"] == "en_attente_autorisation"
    grab = {**body, "kind": "prelever_specimen", "params": {"bras": 3, "logement": 1}}
    assert client.post("/api/deep/commands", json=grab, headers=auth(boss)).status_code == 422
    grab["params"]["bras"] = 2
    assert client.post("/api/deep/commands", json=grab, headers=auth(boss)).status_code == 201
