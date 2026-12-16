"""Create an administrator out of band, without putting credentials in shell history."""

import os
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth import create_user
from backend.app.schemas import Registration


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    try:
        data = Registration(
            name=input("Name: "),
            email=input("Email: "),
            password=getpass("Password (12–128 characters): "),
        )
        with Session(engine, expire_on_commit=False) as db:
            user = create_user(db, data, "admin")
            print(f"Administrator {user.id} created.")
    except (ValidationError, IntegrityError):
        raise SystemExit("Invalid details or an existing account.") from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
