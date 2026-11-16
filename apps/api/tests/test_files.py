"""Fichiers scientifiques : formats acceptés, empreinte, original intact, droits."""

import hashlib

from conftest import auth, login, make_user


def test_depot_et_telechargement(client, db):
    make_user(db, email="t@example.org", role="taxonomiste")
    tok = login(client, "t@example.org")
    content = b">seq1\nACGTACGTAC\n"
    r = client.post("/api/files", files={"file": ("echantillon.fasta", content, "text/plain")},
                    data={"description": "séquence de test"}, headers=auth(tok))
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["sha256"] == hashlib.sha256(content).hexdigest() and body["kind"] == "sequence"
    d = client.get(f"/api/files/{body['id']}/download", headers=auth(tok))
    assert d.content == content and d.headers["x-content-sha256"] == body["sha256"]
    again = client.post("/api/files", files={"file": ("copie.fasta", content, "text/plain")}, headers=auth(tok))
    assert again.json()["sha256"] == body["sha256"]  # même contenu : un seul original conservé
    assert client.get("/api/files", headers=auth(tok)).json()["total"] == 2


def test_formats_et_roles(client, db):
    make_user(db, email="c@example.org", role="chercheur")
    make_user(db, email="e@example.org", role="etudiant")
    tok = login(client, "c@example.org")
    r = client.post("/api/files", files={"file": ("script.sh", b"echo", "text/plain")}, headers=auth(tok))
    assert r.status_code == 415
    r = client.post("/api/files", files={"file": ("vide.png", b"", "image/png")}, headers=auth(tok))
    assert r.status_code == 422
    etu = login(client, "e@example.org")
    r = client.post("/api/files", files={"file": ("a.png", b"\x89PNG", "image/png")}, headers=auth(etu))
    assert r.status_code == 403
    assert client.get("/api/files").status_code == 401


def test_depot_desactive_sans_stockage_permanent(client, db, monkeypatch):
    import io

    from test_phase2 import _user

    from taxonomia.core.config import get_settings

    monkeypatch.setattr(get_settings(), "uploads_enabled", False)
    tok = _user(client, db, "chercheur", "demo@example.org")
    r = client.post("/api/files", files={"file": ("a.png", io.BytesIO(b"x" * 10), "image/png")},
                    headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 503 and "démonstration" in r.json()["detail"]
