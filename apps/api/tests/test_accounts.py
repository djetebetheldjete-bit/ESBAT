from conftest import STRONG_PASSWORD, auth, login, make_user


def register(client, email="nouveau@example.org", password=STRONG_PASSWORD):
    return client.post("/api/auth/register",
                       json={"email": email, "password": password, "full_name": "Awa Koné"})


def test_register_creates_observer_and_session(client):
    r = register(client, email="Awa@Example.org")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["email"] == "awa@example.org"
    assert body["user"]["role"] == "visiteur"  # jamais de rôle élevé à l'inscription
    assert "taxonomia_refresh" in r.cookies
    me = client.get("/api/auth/me", headers=auth(body["access_token"]))
    assert me.status_code == 200 and me.json()["full_name"] == "Awa Koné"


def test_register_rejects_weak_password_and_duplicates(client):
    r = register(client, password="motdepasse")
    assert r.status_code == 422
    assert r.json()["detail"]["problems"]
    assert register(client).status_code == 201
    assert register(client).status_code == 409


def test_register_rejects_role_injection(client):
    r = client.post("/api/auth/register", json={
        "email": "x@example.org", "password": STRONG_PASSWORD, "full_name": "X", "role": "admin"})
    assert r.status_code == 422  # champ inconnu refusé (extra=forbid)


def test_login_wrong_password_and_rate_limit(client, db):
    make_user(db, "a@example.org")
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": "a@example.org", "password": "Faux-mdp-1234"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": "a@example.org", "password": STRONG_PASSWORD})
    assert r.status_code == 429  # bloqué même avec le bon mot de passe


def test_unknown_email_same_error_as_wrong_password(client, db):
    make_user(db, "a@example.org")
    r1 = client.post("/api/auth/login", json={"email": "inconnu@example.org", "password": "Xx-123456789"})
    r2 = client.post("/api/auth/login", json={"email": "a@example.org", "password": "Xx-123456789"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()


def test_inactive_user_cannot_login(client, db):
    make_user(db, "off@example.org", active=False)
    r = client.post("/api/auth/login", json={"email": "off@example.org", "password": STRONG_PASSWORD})
    assert r.status_code == 403


def test_refresh_rotation_and_reuse_detection(client, db):
    make_user(db, "a@example.org")
    login(client, "a@example.org")
    first = client.cookies.get("taxonomia_refresh")
    r = client.post("/api/auth/refresh")
    assert r.status_code == 200
    second = client.cookies.get("taxonomia_refresh")
    assert second and second != first
    # Rejouer l'ancien jeton (vol simulé) révoque toute la famille
    client.cookies.set("taxonomia_refresh", first, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401
    client.cookies.set("taxonomia_refresh", second, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_logout_revokes_session(client, db):
    make_user(db, "a@example.org")
    login(client, "a@example.org")
    token = client.cookies.get("taxonomia_refresh")
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("taxonomia_refresh", token, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401
    from sqlalchemy import select

    from taxonomia.modules.accounts.models import AuditLog
    log = db.scalars(select(AuditLog).where(AuditLog.action == "auth.logout")).one()
    assert log.target == "a@example.org"  # adresse lisible, pas un identifiant technique


def test_deactivated_user_token_rejected_immediately(client, db):
    user = make_user(db, "a@example.org")
    token = login(client, "a@example.org")
    user.is_active = False
    db.commit()
    assert client.get("/api/auth/me", headers=auth(token)).status_code == 401


def test_change_password_closes_sessions(client, db):
    make_user(db, "a@example.org")
    token = login(client, "a@example.org")
    old_refresh = client.cookies.get("taxonomia_refresh")
    r = client.post("/api/auth/change-password", headers=auth(token),
                    json={"current_password": STRONG_PASSWORD, "new_password": "Nouveau-Mdp-2026?"})
    assert r.status_code == 204
    client.cookies.set("taxonomia_refresh", old_refresh, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401
    login(client, "a@example.org", "Nouveau-Mdp-2026?")


def test_profile_update(client, db):
    make_user(db, "a@example.org")
    token = login(client, "a@example.org")
    r = client.patch("/api/auth/me", headers=auth(token),
                     json={"full_name": "Kouassi Yao", "organization": "Université F. H.-Boigny"})
    assert r.status_code == 200
    assert r.json()["organization"] == "Université F. H.-Boigny"
    r = client.patch("/api/auth/me", headers=auth(token), json={"role": "admin"})
    assert r.status_code == 422


def test_invalid_token_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers=auth("abc.def.ghi")).status_code == 401
