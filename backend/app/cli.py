"""Comandi di amministrazione.

    python -m app.cli create-admin --email tu@esempio.it --name "Nome"
"""

import argparse
import getpass
import sys

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import User
from app.security import hash_password


def create_admin(email: str, name: str, password: str | None) -> None:
    password = password or getpass.getpass("Password (minimo 8 caratteri): ")
    if len(password) < 8:
        sys.exit("La password deve avere almeno 8 caratteri.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(func.lower(User.email) == email.lower())):
            sys.exit(f"L'utente {email} esiste già.")
        db.add(User(email=email.lower(), name=name, password_hash=hash_password(password), is_admin=True))
        db.commit()
    print(f"Amministratore {email} creato.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="Crea un utente amministratore")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--password", help="Se omessa viene chiesta a terminale")
    args = parser.parse_args()
    if args.command == "create-admin":
        create_admin(args.email, args.name, args.password)


if __name__ == "__main__":
    main()
