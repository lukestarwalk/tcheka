import argparse
import getpass
import sys

from sqlalchemy import select

from app.db import get_sessionmaker
from app.models import Role, User
from app.security import hash_password

MIN_PASSWORD = 8


def create_admin(email: str, password: str) -> User:
    email = email.strip().lower()
    with get_sessionmaker()() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            raise ValueError("Já existe um utilizador com este email.")
        user = User(email=email, password_hash=hash_password(password), role=Role.ADMIN.value)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="cria um utilizador admin")
    admin.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    if args.command == "create-admin":
        password = getpass.getpass("Password: ")
        if len(password) < MIN_PASSWORD:
            print(f"A password tem de ter pelo menos {MIN_PASSWORD} caracteres.", file=sys.stderr)
            return 1
        if password != getpass.getpass("Repetir password: "):
            print("As passwords não coincidem.", file=sys.stderr)
            return 1
        try:
            user = create_admin(args.email, password)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"Admin criado: {user.id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
