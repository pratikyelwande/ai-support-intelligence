"""Create a private local configuration. No network access or project dependencies."""

import os
import secrets
from getpass import getpass
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]


def create_env(root: Path, username: str, password: str) -> Path:
    url = "postgresql+psycopg:///support"
    if username:
        login = quote(username, safe="")
        if password:
            login += ":" + quote(password, safe="")
        url = f"postgresql+psycopg://{login}@localhost:5432/support"
    template = (root / ".env.example").read_text(encoding="utf-8")
    values = {"JWT_SECRET": secrets.token_urlsafe(48), "DATABASE_URL": url}
    lines = []
    for line in template.splitlines():
        key = line.partition("=")[0]
        lines.append(f"{key}={values[key]}" if key in values else line)
    target = root / ".env"
    fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")
    return target


if __name__ == "__main__":
    if (ROOT / ".env").exists():
        raise SystemExit("Kept the existing .env. Edit it directly to change settings.")
    user = input("Local PostgreSQL username (press Enter for Unix peer auth): ").strip()
    password = getpass("Local PostgreSQL password: ") if user else ""
    create_env(ROOT, user, password)
    print(
        "Created .env beside pyproject.toml. Use uv run --env-file .env for backend commands."
    )
