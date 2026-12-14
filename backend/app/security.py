"""Accesso: password, sessioni nel cookie, seconda verifica, permessi per ruolo e registro."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import AuditEntry, User, UserSession
from app.permissions import permissions_of, required_permission

ALGORITHM = "HS256"
COOKIE_NAME = "ftth_session"
# Le richieste di scrittura dal browser devono avere questa intestazione: un sito esterno non può
# aggiungerla (difesa CSRF insieme a SameSite=Strict).
CSRF_HEADER = "x-ftth"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Durante il cambio password obbligatorio restano possibili solo queste chiamate.
PASSWORD_CHANGE_PATHS = {"/api/auth/me", "/api/auth/password", "/api/auth/logout"}

_DUMMY_HASH = bcrypt.hashpw(b"password-che-non-esiste", bcrypt.gensalt()).decode()


def now() -> datetime:
    """Ora UTC senza fuso, come le colonne del database."""
    return datetime.now(UTC).replace(tzinfo=None)


# --- password -----------------------------------------------------------------

COMMON_PASSWORDS = {
    "password", "password1", "password123", "password1234", "123456789012", "qwertyuiopas", "passwordpassword",
    "amministratore", "administrator", "benvenuto123", "cambiami12345", "iloveyou1234", "1234567890ab",
    "abcdefghijkl", "qwerty123456", "letmein12345", "welcome12345", "fibraottica1", "fibraottica123",
}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    """Confronto a tempo costante; senza utente si verifica comunque un hash fittizio."""
    try:
        return bcrypt.checkpw(password.encode()[:72], (hashed or _DUMMY_HASH).encode()) and hashed is not None
    except ValueError:
        return False


def password_problems(password: str, email: str = "", name: str = "") -> list[str]:
    problems = []
    if len(password) < 12:
        problems.append("lunga almeno 12 caratteri")
    if len(password) > 128:
        problems.append("lunga al massimo 128 caratteri")
    lower = password.lower()
    if lower in COMMON_PASSWORDS or len(set(lower)) < 5:
        problems.append("non comune né ripetitiva")
    local = email.split("@")[0].lower()
    if (len(local) >= 4 and local in lower) or any(len(p) >= 4 and p in lower for p in name.lower().split()):
        problems.append("senza il tuo nome o la tua email dentro")
    classes = sum(any(f(c) for c in password) for f in (str.islower, str.isupper, str.isdigit, lambda c: not c.isalnum()))
    if classes < 3:
        problems.append("fatta con almeno tre tipi tra minuscole, maiuscole, cifre e simboli")
    return problems


def check_password(password: str, email: str = "", name: str = "") -> None:
    problems = password_problems(password, email, name)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La password deve essere: " + "; ".join(problems) + ".")


def temporary_password() -> str:
    """Password provvisoria da cambiare al primo accesso."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(14)) + secrets.choice("!?#%+=")
        if not password_problems(pw):
            return pw


# --- richieste ----------------------------------------------------------------


def client_ip(request: Request) -> str:
    # Caddy sostituisce X-Forwarded-For con l'IP del client; nginx vi aggiunge il proprio.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64]


def audit(db: Session, request: Request | None, user: User | None, action: str, detail: str | None = None,
          email: str | None = None) -> None:
    db.add(
        AuditEntry(
            user_id=user.id if user else None,
            user_email=(user.email if user else email),
            ip=client_ip(request) if request else None,
            action=action,
            detail=(detail or "")[:1000] or None,
        )
    )


# --- sessioni -----------------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, request: Request) -> str:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    t = now()
    db.add(
        UserSession(
            token_hash=_token_hash(token),
            user_id=user.id,
            last_seen_at=t,
            expires_at=t + timedelta(hours=settings.session_max_hours),
            ip=client_ip(request),
            user_agent=(request.headers.get("user-agent") or "")[:255],
        )
    )
    return token


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_max_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", secure=get_settings().cookie_secure, httponly=True, samesite="strict")


def revoke_sessions(db: Session, user_id: int, keep_token_hash: str | None = None) -> None:
    query = delete(UserSession).where(UserSession.user_id == user_id)
    if keep_token_hash:
        query = query.where(UserSession.token_hash != keep_token_hash)
    db.execute(query)


def _request_token(request: Request) -> tuple[str | None, bool]:
    """Token della richiesta e se arriva dal cookie (true) o dall'intestazione Authorization."""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None, False
    return request.cookies.get(COOKIE_NAME), True


def _unauthorized(detail: str = "Accesso richiesto") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def current_session(request: Request, db: Session) -> tuple[User, UserSession]:
    token, from_cookie = _request_token(request)
    if not token:
        raise _unauthorized()
    session = db.scalar(select(UserSession).where(UserSession.token_hash == _token_hash(token)))
    if session is None:
        raise _unauthorized()
    settings = get_settings()
    t = now()
    if t >= session.expires_at or t - session.last_seen_at > timedelta(minutes=settings.session_idle_minutes):
        db.delete(session)
        db.commit()
        raise _unauthorized("Sessione scaduta: accedi di nuovo")
    user = db.get(User, session.user_id)
    if user is None or not user.active:
        raise _unauthorized()
    if from_cookie and request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Richiesta non valida")
    if t - session.last_seen_at > timedelta(seconds=30):
        session.last_seen_at = t
        db.commit()
    return user, session


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Utente della sessione, con il controllo dei permessi del suo ruolo per questa richiesta."""
    user, session = current_session(request, db)
    request.state.user = user
    request.state.actor = (user.id, user.email)
    request.state.session_hash = session.token_hash
    path = request.url.path
    if user.must_change_password and path not in PASSWORD_CHANGE_PATHS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Devi cambiare la password prima di continuare")
    needed = required_permission(request.method, path)
    if path.startswith("/api/auth/"):
        needed = "lettura"
    if needed not in permissions_of(user.role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Il tuo ruolo non permette questa operazione")
    return user


def has_permission(user: User, permission: str) -> bool:
    return permission in permissions_of(user.role)


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not has_permission(user, "utenti"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Serve un amministratore")
    return user


# --- accesso in due passi ------------------------------------------------------


def create_pending_token(user: User) -> str:
    """Prova che la password è giusta, valida 5 minuti, per il passo del codice."""
    payload = {"sub": str(user.id), "purpose": "mfa", "exp": datetime.now(UTC) + timedelta(minutes=5),
               "pw": user.password_hash[-12:]}
    return jwt.encode(payload, get_settings().secret_key, algorithm=ALGORITHM)


def read_pending_token(token: str, db: Session) -> User:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=[ALGORITHM])
        if payload.get("purpose") != "mfa":
            raise ValueError
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _unauthorized("Accesso scaduto: inserisci di nuovo la password") from None
    if user is None or not user.active or user.password_hash[-12:] != payload.get("pw"):
        raise _unauthorized("Accesso scaduto: inserisci di nuovo la password")
    return user
