import os
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from scripts.init_env import ROOT, create_env


def test_private_local_env(tmp_path: Path, capsys):
    (tmp_path / ".env.example").write_bytes((ROOT / ".env.example").read_bytes())
    path = create_env(tmp_path, "local user", "p@$$:#/%")
    content = path.read_text()
    values = dict(
        line.split("=", 1)
        for line in content.splitlines()
        if line and not line.startswith("#")
    )
    url = make_url(values["DATABASE_URL"])
    assert (url.username, url.password, url.database) == (
        "local user",
        "p@$$:#/%",
        "support",
    )
    assert len(values["JWT_SECRET"]) >= 32
    assert not capsys.readouterr().out
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        create_env(tmp_path, "", "")
    assert path.read_text() == content
