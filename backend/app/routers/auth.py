"""Accesso in due passi (password, poi codice dell'app di autenticazione), sessioni, utenti e registro."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import totp
from app.config import get_settings
from app.db import get_db
from app.models import AuditEntry, User
from app.permissions import ROLE_LABELS, permissions_of
from app.schemas import (
    LoginIn,
    LoginVerifyIn,
    PasswordChangeIn,
    RecoveryCodesIn,
    UserCreate,
    UserUpdate,
)
from app.security import (
    audit,
    check_password,
    clear_session_cookie,
    client_ip,
    create_pending_token,
    create_session,
    current_session,
    get_current_user,
    hash_password,
    now,
    read_pending_token,
    require_admin,
    revoke_sessions,
    set_session_cookie,
    temporary_password,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth"])

GENERIC_LOGIN_ERROR = "Email o password errati"

# Tentativi falliti per indirizzo IP (in memoria): oltre la soglia, attesa obbligatoria.
IP_WINDOW_S = 15 * 60
IP_MAX_FAILURES = 30
_ip_failures: dict[str, deque] = defaultdict(deque)
_ip_lock = threading.Lock()


def _ip_blocked(ip: str) -> bool:
    with _ip_lock:
        q = _ip_failures[ip]
        while q and q[0] < time.time() - IP_WINDOW_S:
            q.popleft()
        return len(q) >= IP_MAX_FAILURES


def _ip_failed(ip: str) -> None:
    with _ip_lock:
        _ip_failures[ip].append(time.time())


def reset_ip_failures() -> None:
    with _ip_lock:
        _ip_failures.clear()


def user_out(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "role_label": ROLE_LABELS.get(user.role, user.role),
        "is_admin": user.is_admin,
        "permissions": sorted(permissions_of(user.role)),
        "must_change_password": user.must_change_password,
        "totp_enabled": user.totp_enabled,
    }


def admin_user_out(user: User) -> dict:
    t = now()
    return {
        **user_out(user),
        "active": user.active,
        "locked": bool(user.locked_until and user.locked_until > t),
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
        "recovery_codes_left": len(user.recovery_codes or []),
    }


def _register_failure(db: Session, request: Request, user: User | None, email: str, reason: str) -> None:
    settings = get_settings()
    _ip_failed(client_ip(request))
    if user is not None:
        user.failed_logins += 1
        if user.failed_logins >= settings.login_max_failures:
            user.locked_until = now() + timedelta(minutes=settings.login_lock_minutes)
            user.failed_logins = 0
            audit(db, request, user, "account_bloccato", f"{settings.login_max_failures} tentativi falliti")
    audit(db, request, user, "accesso_fallito", reason, email=email)
    db.commit()


def _check_lock(user: User | None) -> None:
    if user is not None and user.locked_until and user.locked_until > now():
        minutes = max(1, int((user.locked_until - now()).total_seconds() // 60) + 1)
        raise HTTPException(status.HTTP_423_LOCKED, f"Account bloccato per troppi tentativi: riprova tra {minutes} minuti.")


def _finish_login(db: Session, request: Request, response: Response, user: User, detail: str) -> dict:
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now()
    token = create_session(db, user, request)
    audit(db, request, user, "accesso", detail)
    db.commit()
    set_session_cookie(response, token)
    return {"step": "fatto", "user": user_out(user)}


@router.post("/auth/login")
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Primo passo: email e password. Poi serve il codice dell'app (o la sua attivazione)."""
    if _ip_blocked(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Troppi tentativi da questo indirizzo: riprova più tardi.")
    email = data.email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    ok = verify_password(data.password, user.password_hash if user else None)
    _check_lock(user)
    if not ok or user is None or not user.active:
        _register_failure(db, request, user, email, "password errata" if user else "utente inesistente")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    settings = get_settings()
    if not settings.totp_required and not user.totp_enabled:
        return _finish_login(db, request, response, user, "solo password")
    pending = create_pending_token(user)
    if user.totp_enabled:
        return {"step": "codice", "pending": pending}
    # Prima volta: si attiva l'app di autenticazione.
    if not user.totp_secret:
        user.totp_secret = totp.new_secret()
        db.commit()
    uri = totp.provisioning_uri(user.totp_secret, user.email, settings.totp_issuer)
    return {"step": "attivazione", "pending": pending, "secret": user.totp_secret, "otpauth_uri": uri,
            "qr": totp.qr_svg_data_uri(uri)}


@router.post("/auth/login/verify")
def login_verify(data: LoginVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Secondo passo: codice a 6 cifre dell'app, oppure un codice di recupero."""
    if _ip_blocked(client_ip(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Troppi tentativi da questo indirizzo: riprova più tardi.")
    user = read_pending_token(data.pending, db)
    _check_lock(user)
    code = data.code.strip()

    if user.totp_enabled:
        hashed = totp.hash_recovery(code)
        if "-" in code and hashed in (user.recovery_codes or []):
            user.recovery_codes = [h for h in user.recovery_codes if h != hashed]
            left = len(user.recovery_codes)
            result = _finish_login(db, request, response, user, f"codice di recupero (ne restano {left})")
            result["recovery_codes_left"] = left
            return result
        step = totp.verify(user.totp_secret, code, user.totp_last_step)
        if step is None:
            _register_failure(db, request, user, user.email, "codice errato")
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Codice non valido o già usato")
        user.totp_last_step = step
        return _finish_login(db, request, response, user, "password e codice")

    # Attivazione: il primo codice giusto conferma l'app e genera i codici di recupero.
    if not user.totp_secret:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Accesso scaduto: inserisci di nuovo la password")
    step = totp.verify(user.totp_secret, code, None)
    if step is None:
        _register_failure(db, request, user, user.email, "codice di attivazione errato")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Codice non valido: controlla l'ora del telefono e riprova")
    codes = totp.new_recovery_codes()
    user.totp_enabled = True
    user.totp_last_step = step
    user.recovery_codes = [totp.hash_recovery(c) for c in codes]
    audit(db, request, user, "verifica_attivata")
    result = _finish_login(db, request, response, user, "attivazione app di autenticazione")
    result["recovery_codes"] = codes
    return result


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> None:
    try:
        user, session = current_session(request, db)
    except HTTPException:
        clear_session_cookie(response)
        return
    db.delete(session)
    audit(db, request, user, "uscita")
    db.commit()
    clear_session_cookie(response)


@router.post("/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(request: Request, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    revoke_sessions(db, user.id)
    audit(db, request, user, "uscita_ovunque")
    db.commit()
    clear_session_cookie(response)


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)) -> dict:
    return user_out(user)


@router.post("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(data: PasswordChangeIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "La password attuale non è corretta")
    if data.current_password == data.new_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "La nuova password deve essere diversa da quella attuale")
    check_password(data.new_password, user.email, user.name)
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = False
    user.password_changed_at = now()
    # Le altre sessioni (altri dispositivi) vengono chiuse.
    revoke_sessions(db, user.id, keep_token_hash=request.state.session_hash)
    audit(db, request, user, "password_cambiata")
    db.commit()


@router.post("/auth/recovery-codes")
def new_recovery_codes(data: RecoveryCodesIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Password non corretta")
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Attiva prima l'app di autenticazione")
    codes = totp.new_recovery_codes()
    user.recovery_codes = [totp.hash_recovery(c) for c in codes]
    audit(db, request, user, "codici_recupero_rigenerati")
    db.commit()
    return {"recovery_codes": codes}


# --- gestione utenti (amministratore) ------------------------------------------


@router.get("/users")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> list[dict]:
    return [admin_user_out(u) for u in db.scalars(select(User).order_by(func.lower(User.name)))]


@router.get("/users/roles")
def list_roles(_: User = Depends(require_admin)) -> list[dict]:
    return [{"role": r, "label": label, "permissions": sorted(permissions_of(r))} for r, label in ROLE_LABELS.items()]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(data: UserCreate, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    email = data.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email già registrata")
    password = temporary_password()
    user = User(email=email, name=data.name.strip(), role=data.role, password_hash=hash_password(password),
                must_change_password=True)
    db.add(user)
    db.flush()
    audit(db, request, admin, "utente_creato", f"{email} ({data.role})")
    db.commit()
    return {**admin_user_out(user), "temporary_password": password}


def _target(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utente non trovato")
    return user


def _other_admins(db: Session, user: User) -> int:
    return db.scalar(select(func.count(User.id)).where(User.role == "amministratore", User.active, User.id != user.id)) or 0


@router.patch("/users/{user_id}")
def update_user(user_id: int, data: UserUpdate, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    user = _target(db, user_id)
    changes = data.model_dump(exclude_unset=True)
    losing_admin = (changes.get("role", user.role) != "amministratore" or changes.get("active", user.active) is False)
    if user.role == "amministratore" and losing_admin and _other_admins(db, user) == 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "Deve restare almeno un amministratore attivo")
    if changes.get("email") and changes["email"].lower() != user.email:
        email = changes["email"].lower()
        if db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != user.id)):
            raise HTTPException(status.HTTP_409_CONFLICT, f"L'email {email} è già usata da un altro utente")
        changes["email"] = f"{user.email} → {email}"
        user.email = email
    if "name" in changes and changes["name"]:
        user.name = changes["name"].strip()
    if changes.get("role"):
        user.role = changes["role"]
    if "active" in changes and changes["active"] is not None:
        user.active = changes["active"]
        if not user.active:
            revoke_sessions(db, user.id)
    audit(db, request, admin, "utente_modificato", f"{user.email}: {changes}")
    db.commit()
    return admin_user_out(user)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    user = _target(db, user_id)
    password = temporary_password()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    revoke_sessions(db, user.id)
    audit(db, request, admin, "password_reimpostata", user.email)
    db.commit()
    return {"temporary_password": password}


@router.post("/users/{user_id}/reset-2fa")
def reset_2fa(user_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    user = _target(db, user_id)
    user.totp_secret = None
    user.totp_enabled = False
    user.totp_last_step = None
    user.recovery_codes = []
    revoke_sessions(db, user.id)
    audit(db, request, admin, "verifica_azzerata", user.email)
    db.commit()
    return admin_user_out(user)


@router.post("/users/{user_id}/unlock")
def unlock(user_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    user = _target(db, user_id)
    user.failed_logins = 0
    user.locked_until = None
    audit(db, request, admin, "account_sbloccato", user.email)
    db.commit()
    return admin_user_out(user)


@router.post("/users/{user_id}/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_user(user_id: int, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)) -> None:
    user = _target(db, user_id)
    revoke_sessions(db, user.id)
    audit(db, request, admin, "sessioni_chiuse", user.email)
    db.commit()


@router.get("/audit")
def audit_log(
    limit: int = Query(200, ge=1, le=2000),
    user_id: int | None = None,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict]:
    query = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)
    if user_id is not None:
        query = query.where(AuditEntry.user_id == user_id)
    return [
        {"id": e.id, "at": e.at, "user_email": e.user_email, "ip": e.ip, "action": e.action, "detail": e.detail}
        for e in db.scalars(query)
    ]
