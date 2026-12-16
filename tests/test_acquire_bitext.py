"""Offline acquisition tests using synthetic CSV bytes and a temporary manifest."""

import hashlib
import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError

import pytest

from scripts import acquire_bitext as bitext

REVISION = "a" * 40
LICENSE = "example-1.0"
LOCK = ("--lock", REVISION, "--expect-license", LICENSE)
CSV = (
    b"flags,instruction,category,intent,response\r\n"
    b'X,"Example, with comma",orders,order_status,"Two\nlines"\r\n'
    b",Another example,orders,cancel_order,Example response\r\n"
)
DIGEST = hashlib.sha256(CSV).hexdigest()
INFO_URL = f"{bitext.API}/revision/{REVISION}?blobs=true"
FILE_URL = f"{bitext.SOURCE}/resolve/{REVISION}/sample%20data.csv"


@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    manifest = json.loads(bitext.MANIFEST.read_text())
    assert manifest["expected_intents"] == 27
    manifest.update(snapshot=None, expected_intents=2)
    monkeypatch.setattr(bitext, "MANIFEST", tmp_path / "manifest.json")
    bitext.MANIFEST.write_text(json.dumps(manifest))
    monkeypatch.setenv("BITEXT_DATA_DIR", str(tmp_path / "raw"))
    info = {
        "id": bitext.DATASET,
        "sha": REVISION,
        "cardData": {"license": LICENSE},
        "siblings": [
            {"rfilename": "README.md"},
            {"rfilename": "sample data.csv", "lfs": {"sha256": DIGEST}},
        ],
    }
    state = {"info": info, "csv": CSV, "requests": []}

    def fake_open(url: str, timeout: int) -> io.BytesIO:
        assert timeout > 0
        state["requests"].append(url)
        if url in (f"{bitext.API}?blobs=true", INFO_URL):
            return io.BytesIO(json.dumps(info).encode())
        assert url == FILE_URL
        return io.BytesIO(state["csv"])

    monkeypatch.setattr(bitext, "urlopen", fake_open)
    return state


def run(monkeypatch, capsys, *args, status=0) -> dict:
    monkeypatch.setattr(sys, "argv", ["acquire_bitext.py", *args])
    assert bitext.main() == status
    result = capsys.readouterr()
    assert not (result.out if status else result.err)
    return json.loads(result.err if status else result.out)


def test_requires_explicit_pin_and_inspects_only_metadata(hub, monkeypatch, capsys):
    assert "--inspect" in run(monkeypatch, capsys, status=1)["error"]
    assert hub["requests"] == []
    result = run(monkeypatch, capsys, "--inspect")
    assert result["license"] == LICENSE
    assert result["revision"] == REVISION
    assert REVISION in result["card"]
    assert hub["requests"] == [f"{bitext.API}?blobs=true"]
    assert json.loads(bitext.MANIFEST.read_text())["snapshot"] is None


def test_lock_reuse_and_reproduce(hub, tmp_path, monkeypatch, capsys):
    result = run(monkeypatch, capsys, *LOCK)
    assert hub["requests"] == [INFO_URL, FILE_URL]
    path = tmp_path / "raw" / f"bitext-{REVISION}.csv"
    assert path.read_bytes() == CSV
    assert result == {"file": path.name, "rows": 2, "intents": 2, "sha256": DIGEST}
    locked = bitext.MANIFEST.read_bytes()
    assert json.loads(locked)["snapshot"] == {
        "revision": REVISION,
        "license": LICENSE,
        "filename": "sample data.csv",
        "sha256": DIGEST,
        "counts": {"rows": 2, "intents": 2},
    }
    hub["requests"].clear()
    assert run(monkeypatch, capsys) == result
    assert "Already pinned" in run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert hub["requests"] == []
    path.unlink()
    assert run(monkeypatch, capsys) == result
    assert path.read_bytes() == CSV
    assert hub["requests"] == [INFO_URL, FILE_URL]
    assert bitext.MANIFEST.read_bytes() == locked


@pytest.mark.parametrize(
    "license_id", [None, "", "other", "unknown", "changed", ["a", "b"]]
)
def test_license_must_be_explicit_and_match(hub, license_id, monkeypatch, capsys):
    hub["info"]["cardData"]["license"] = license_id
    assert "license" in run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert hub["requests"] == [INFO_URL]


def test_rejects_mutable_refs_and_wrong_revision(hub, monkeypatch, capsys):
    run(monkeypatch, capsys, "--lock", "main", "--expect-license", LICENSE, status=1)
    assert hub["requests"] == []
    hub["info"]["sha"] = "b" * 40
    assert "revision" in run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert hub["requests"] == [INFO_URL]


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (CSV.replace(b"response", b"message"), "header"),
        (CSV + b"private text,too short\n", "record"),
        (CSV.replace(b"Another example", b" "), "record"),
        (CSV.replace(b"cancel_order", b""), "record"),
        (CSV.replace(b"cancel_order", b"order_status"), "intents"),
        (CSV + b'"unterminated', "Malformed"),
        (b"\xff", "Malformed"),
    ],
)
def test_invalid_schema_never_publishes(
    hub, content, reason, tmp_path, monkeypatch, capsys
):
    hub["csv"] = content
    hub["info"]["siblings"][1]["lfs"]["sha256"] = hashlib.sha256(content).hexdigest()
    error = run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert reason in error
    assert "private text" not in error
    assert not list((tmp_path / "raw").iterdir())
    assert json.loads(bitext.MANIFEST.read_text())["snapshot"] is None


def test_corrupt_download_and_cache(hub, tmp_path, monkeypatch, capsys):
    hub["csv"] = b"partial"
    assert "SHA-256" in run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert not list((tmp_path / "raw").iterdir())
    hub["csv"] = CSV
    path = tmp_path / "raw" / run(monkeypatch, capsys, *LOCK)["file"]
    path.write_bytes(b"existing data")
    hub["requests"].clear()
    assert "SHA-256" in run(monkeypatch, capsys, status=1)["error"]
    assert path.read_bytes() == b"existing data"
    assert hub["requests"] == []


def test_license_drift_stops_redownload(hub, tmp_path, monkeypatch, capsys):
    path = tmp_path / "raw" / run(monkeypatch, capsys, *LOCK)["file"]
    path.unlink()
    hub["requests"].clear()
    hub["info"]["cardData"]["license"] = "changed"
    assert "metadata" in run(monkeypatch, capsys, status=1)["error"]
    assert hub["requests"] == [INFO_URL]


def test_no_signed_url_in_errors(hub, monkeypatch, capsys):
    def denied(url, timeout):
        raise HTTPError(url + "?secret=value", 403, "denied", {}, None)

    monkeypatch.setattr(bitext, "urlopen", denied)
    assert run(monkeypatch, capsys, *LOCK, status=1) == {
        "error": "Hub request failed (HTTP 403)."
    }


@pytest.mark.parametrize(
    "issue", ["wrong_source", "no_license", "no_hash", "ambiguous_csv", "parent_path"]
)
def test_untrusted_metadata_stops_before_download(issue, hub, monkeypatch, capsys):
    info = hub["info"]
    csv_file = info["siblings"][1]
    if issue == "wrong_source":
        info["id"] = "another/dataset"
    elif issue == "no_license":
        del info["cardData"]
    elif issue == "no_hash":
        del csv_file["lfs"]
    elif issue == "ambiguous_csv":
        info["siblings"].append({"rfilename": "other.csv"})
    elif issue == "parent_path":
        csv_file["rfilename"] = "../data.csv"
    run(monkeypatch, capsys, *LOCK, status=1)
    assert hub["requests"] == [INFO_URL]
    assert json.loads(bitext.MANIFEST.read_text())["snapshot"] is None


def test_size_limit_removes_staged_bytes(hub, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bitext, "MAX_BYTES", 10)
    assert "limit" in run(monkeypatch, capsys, *LOCK, status=1)["error"]
    assert not list((tmp_path / "raw").iterdir())
    assert json.loads(bitext.MANIFEST.read_text())["snapshot"] is None


def test_counts_are_verified_on_cached_reads(hub, monkeypatch, capsys):
    run(monkeypatch, capsys, *LOCK)
    manifest = json.loads(bitext.MANIFEST.read_text())
    manifest["snapshot"]["counts"]["rows"] += 1
    bitext.MANIFEST.write_text(json.dumps(manifest))
    hub["requests"].clear()
    assert "counts" in run(monkeypatch, capsys, status=1)["error"]
    assert hub["requests"] == []


def test_version_one_manifest_is_pinned():
    """Verify the checked-in contract without fetching any data."""
    manifest = json.loads(bitext.MANIFEST.read_text())
    assert manifest["manifest_version"] == 1
    assert manifest["source"] == bitext.SOURCE
    snapshot = manifest["snapshot"]
    bitext.check_snapshot(snapshot)
    assert snapshot["license"] == "cdla-sharing-1.0"
    assert snapshot["counts"] == {"rows": 26872, "intents": 27}
