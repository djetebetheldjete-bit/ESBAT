"""Hachage des mots de passe (Argon2id) et jetons (JWT d'accès, jetons de rafraîchissement opaques)."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from taxonomia.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id, paramètres recommandés par la RFC 9106 (profil par défaut)

# Hachage factice utilisé quand l'e-mail n'existe pas : le temps de réponse reste le même,
# ce qui empêche de deviner quels comptes existent.
_DUMMY_HASH = _hasher.hash("taxonomia-dummy-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=s.access_token_minutes)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
        "type": "access",
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), s.access_token_minutes * 60


def decode_access_token(token: str) -> dict:
    s = get_settings()
    payload = jwt.decode(
        token, s.jwt_secret, algorithms=[s.jwt_algorithm], options={"require": ["exp", "sub"]}
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("type de jeton invalide")
    return payload


def new_refresh_token() -> tuple[str, str]:
    """Renvoie (jeton en clair pour le cookie, hachage SHA-256 à stocker)."""
    token = secrets.token_urlsafe(48)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


PASSWORD_MIN_LENGTH = 12


def password_problems(password: str, email: str | None = None) -> list[str]:
    problems = []
    if len(password) < PASSWORD_MIN_LENGTH:
        problems.append(f"au moins {PASSWORD_MIN_LENGTH} caractères")
    if len(password) > 256:
        problems.append("256 caractères au maximum")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        problems.append("au moins 3 types parmi minuscules, majuscules, chiffres, symboles")
    if email and email.split("@")[0].lower() in password.lower() and len(email.split("@")[0]) >= 4:
        problems.append("ne doit pas contenir votre adresse e-mail")
    return problems
