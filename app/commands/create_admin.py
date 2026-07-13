import argparse
import asyncio
import getpass
from collections.abc import Sequence

from tortoise import Tortoise
from tortoise.exceptions import IntegrityError

from app.models.admin import User
from app.settings import TORTOISE_ORM
from app.utils.password import get_password_hash


def validate_admin_input(username: str, email: str, password: str) -> None:
    normalized_password = password.casefold()
    if normalized_password in {"123456", "password"}:
        raise ValueError("Password is not allowed")
    if normalized_password == username.casefold():
        raise ValueError("Password must not match username")
    if len(password) < 12:
        raise ValueError("password must be at least 12 characters")

    if "@" not in email:
        raise ValueError("email must contain @")


async def create_admin(username: str, email: str, password: str) -> None:
    validate_admin_input(username, email, password)
    try:
        await Tortoise.init(config=TORTOISE_ORM)
        if await User.exists(username=username):
            raise ValueError("username already exists")
        if await User.exists(email=email):
            raise ValueError("email already exists")

        try:
            await User.create(
                username=username,
                email=email,
                password=get_password_hash(password),
                is_active=True,
                is_superuser=True,
            )
        except IntegrityError as exc:
            raise ValueError("Username or email already exists") from exc
    finally:
        await Tortoise.close_connections()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create an administrator account")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    password = getpass.getpass("Password: ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("passwords do not match")

    try:
        asyncio.run(create_admin(args.username, args.email, password))
    except ValueError as exc:
        parser.error(str(exc))

    print(f"Administrator {args.username} created.")


if __name__ == "__main__":
    main()
