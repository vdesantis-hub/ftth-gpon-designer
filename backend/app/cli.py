"""Comandi di amministrazione.

    python -m app.cli create-admin --email tu@esempio.it --name "Nome"
    python -m app.cli reset-2fa --email tu@esempio.it      (telefono perso, senza codici di recupero)
    python -m app.cli unlock --email tu@esempio.it
"""

import argparse
import getpass
import sys

from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.models import User, UserSession
from app.security import hash_password, password_problems


def _user(db, email: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower()))
    if user is None:
        sys.exit(f"Utente {email} non trovato.")
    return user


def create_admin(email: str, name: str, password: str | None) -> None:
    password = password or getpass.getpass("Password (almeno 12 caratteri, tre tipi tra minuscole, maiuscole, cifre e simboli): ")
    problems = password_problems(password, email, name)
    if problems:
        sys.exit("La password deve essere: " + "; ".join(problems) + ".")
    with SessionLocal() as db:
        if db.scalar(select(User).where(func.lower(User.email) == email.lower())):
            sys.exit(f"L'utente {email} esiste già.")
        db.add(User(email=email.lower(), name=name, password_hash=hash_password(password), role="amministratore"))
        db.commit()
    print(f"Amministratore {email} creato. Al primo accesso attiverà l'app di autenticazione.")


def reset_2fa(email: str) -> None:
    with SessionLocal() as db:
        user = _user(db, email)
        user.totp_secret = None
        user.totp_enabled = False
        user.totp_last_step = None
        user.recovery_codes = []
        db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        db.commit()
    print(f"Verifica azzerata per {email}: al prossimo accesso attiverà di nuovo l'app.")


def unlock(email: str) -> None:
    with SessionLocal() as db:
        user = _user(db, email)
        user.failed_logins = 0
        user.locked_until = None
        db.commit()
    print(f"{email} sbloccato.")


def set_email(email: str, new_email: str) -> None:
    new_email = new_email.strip().lower()
    if "@" not in new_email:
        sys.exit("Email non valida.")
    with SessionLocal() as db:
        user = _user(db, email)
        if db.scalar(select(User).where(func.lower(User.email) == new_email, User.id != user.id)):
            sys.exit(f"L'email {new_email} è già usata da un altro utente.")
        user.email = new_email
        db.commit()
    print(f"Email cambiata: {email} → {new_email}. La password e l'app di autenticazione restano le stesse.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="Crea un utente amministratore")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--password", help="Se omessa viene chiesta a terminale")
    for name, help_text in (("reset-2fa", "Azzera l'app di autenticazione di un utente"), ("unlock", "Sblocca un utente")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--email", required=True)
    change = sub.add_parser("set-email", help="Cambia l'email (nome di accesso) di un utente")
    change.add_argument("--email", required=True, help="Email attuale")
    change.add_argument("--new-email", required=True)
    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin(args.email, args.name, args.password)
    elif args.command == "reset-2fa":
        reset_2fa(args.email)
    elif args.command == "unlock":
        unlock(args.email)
    elif args.command == "set-email":
        set_email(args.email, args.new_email)


if __name__ == "__main__":
    main()
