"""Rehearse a release on loopback with a private PostgreSQL schema and synthetic accounts."""

import argparse
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from http.client import HTTPConnection, HTTPSConnection
from importlib.metadata import version
from pathlib import Path
from threading import Thread
from uuid import uuid4

import numpy as np
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.auth import create_user
from backend.app.main import create_app
from backend.app.schemas import Registration
from ml.inference.intent import load_model
from rag.runtime import Runtime
from rag.search import load
from scripts.tls_proxy import Proxy, proxy

ROOT = Path(__file__).resolve().parents[1]
API = "/api/v1"
EMAIL = "release-admin@example.org"
QUESTION = "Help me track my order"


@contextmanager
def isolated_database(url: str) -> Iterator[Engine]:
    """Never migrate a caller's existing schema, even when PostgreSQL options are set."""
    if make_url(url).drivername != "postgresql+psycopg":
        raise ValueError("Use a disposable PostgreSQL TEST_DATABASE_URL with psycopg")
    name = "demo_" + uuid4().hex
    parent = create_engine(url, hide_parameters=True)
    private = create_engine(
        url, connect_args={"options": "-csearch_path=" + name}, hide_parameters=True
    )
    try:
        with parent.begin() as conn:
            conn.execute(CreateSchema(name))
        try:
            with private.begin() as conn:
                if conn.exec_driver_sql("SELECT current_schema()").scalar_one() != name:
                    raise RuntimeError("Private schema not selected")
                config = Config(str(ROOT / "alembic.ini"))
                config.attributes["connection"] = conn
                command.upgrade(config, "head")
                command.check(config)
            yield private
        finally:
            private.dispose()
            with parent.begin() as conn:
                conn.execute(DropSchema(name, cascade=True))
    finally:
        parent.dispose()


def manual_triage() -> None:
    """Deliberately exercise the manual workflow even if a checkpoint exists."""
    return


@contextmanager
def serve(engine: Engine, mode: str) -> Iterator[int]:
    runtime = Runtime(load("local")) if mode != "manual" else Runtime()
    app = create_app(
        engine=engine,
        secret=secrets.token_hex(48),
        rag=runtime,
        loader=load_model if mode == "full" else manual_triage,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, access_log=False, log_level="warning", timeout_graceful_shutdown=25
        )
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 120
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Local API startup failed")
                time.sleep(0.05)
            yield port
        finally:
            server.should_exit = True
            thread.join(timeout=35)
            if thread.is_alive():
                raise RuntimeError("API did not stop cleanly")


def call(
    conn: HTTPConnection,
    path: str,
    token: str = "",
    body: dict | None = None,
    expected: int = 200,
) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    conn.request(
        "GET" if body is None else "POST",
        path,
        body=None if body is None else json.dumps(body),
        headers=headers,
    )
    res = conn.getresponse()
    payload = res.read()
    if res.status != expected:
        raise RuntimeError(f"{path} returned {res.status}, expected {expected}")
    if expected == 200 and not res.getheader("X-Request-ID"):
        raise RuntimeError("Missing request identifier")
    return json.loads(payload)


def check_proxy(local: Proxy) -> HTTPSConnection:
    conn = HTTPSConnection("127.0.0.1", local.port, context=local.context, timeout=30)
    conn.request("GET", "/tickets/123")
    response = conn.getresponse()
    html = response.read()
    if (
        response.status != 200
        or b'id="root"' not in html
        or not response.getheader("Strict-Transport-Security")
        or "frame-ancestors 'none'"
        not in response.getheader("Content-Security-Policy", "")
    ):
        raise RuntimeError("SPA fallback or security headers failed")
    for route in ("/docs", "/openapi.json", "/ready", "/assets/missing.js"):
        conn.request("GET", route)
        response = conn.getresponse()
        response.read()
        if response.status != 404:
            raise RuntimeError(f"Unexpected proxy route {route}")
    large = call(
        conn, API + "/tickets", body={"description": "x" * 32768}, expected=413
    )
    if large["error"]["code"] != "request_too_large":
        raise RuntimeError("Body limit failed")
    return conn


def measure(conn: HTTPConnection, password: str, mode: str, count: int) -> dict:
    """Warm, sequential HTTP timings including auth, body transfer and response decoding."""
    call(conn, API + "/tickets", expected=401)
    login = call(conn, API + "/auth/login", body={"email": EMAIL, "password": password})
    token = login["access_token"]
    cases = {"queue": ("/tickets", None), "overview": ("/analytics/overview", None)}
    if mode == "full":
        cases["predict"] = ("/ai/predict", {"message": QUESTION})
    if mode != "manual":
        call(conn, API + "/knowledge/examples", token, {}, 201)
        result = call(conn, API + "/knowledge/reindex", token, {})
        if not result["fresh"] or result["chunks"] != 10:
            raise RuntimeError("Index creation failed")
        cases["policy"] = ("/ai/playground", {"question": QUESTION})
    times = {}
    for name, (path, body) in cases.items():
        samples = []
        for iteration in range(count + 1):
            start = time.perf_counter()
            response = call(conn, API + path, token, body)
            took = (time.perf_counter() - start) * 1000
            if name == "predict" and response["intent"] != "track_order":
                raise RuntimeError("Unexpected classifier result")
            if name == "policy" and (
                response["citation"] != "D1-v1-C1"
                or "Track package" not in response["draft"]
            ):
                raise RuntimeError("Unexpected policy citation")
            if iteration:
                samples.append(took)
        times[name] = {
            "p50": round(float(np.percentile(samples, 50)), 2),
            "p95": round(float(np.percentile(samples, 95)), 2),
            "samples": [round(t, 3) for t in samples],
        }
    return times


def browser(port: int, tls: Proxy | None, password: str, mode: str) -> None:
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("Install Node.js and npm")
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "DATABASE_URL",
            "TEST_DATABASE_URL",
            "JWT_SECRET",
            "REUSE_VITE",
            "E2E_LOCAL_TLS_PORT",
            "SCREENSHOTS",
            "PGPASSWORD",
            "PGPASSFILE",
            "PGSERVICE",
            "PGSERVICEFILE",
        }
    }
    env.update(
        E2E_ADMIN_EMAIL=EMAIL,
        E2E_ADMIN_PASSWORD=password,
        E2E_MANUAL="0" if mode == "full" else "1",
        E2E_RAG="0" if mode == "manual" else "1",
        SUPPORT_API_ORIGIN=f"http://127.0.0.1:{port}",
        E2E_PREVIEW="1",
    )
    if tls:
        env["E2E_LOCAL_TLS_PORT"] = str(tls.port)
    subprocess.run(
        [npm, "run", "e2e"],
        cwd=ROOT / "frontend",
        env=env,
        check=True,
        stdout=sys.stderr,
        timeout=180,
    )


def run(mode: str, count: int, tls: bool, playwright: bool) -> dict:
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        raise ValueError("Set TEST_DATABASE_URL for an isolated demo")
    password = secrets.token_urlsafe(24)
    with isolated_database(url) as engine:
        with Session(engine) as db:
            create_user(
                db,
                Registration(name="Demo Admin", email=EMAIL, password=password),
                "admin",
            )
        with (
            serve(engine, mode) as port,
            proxy(port) if tls else nullcontext() as local,
        ):
            direct = HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                call(direct, "/health")
                call(direct, "/ready/core")
                call(direct, "/ready", expected=200 if mode == "full" else 503)
                call(direct, "/ready/rag", expected=503)
                # Do not reuse an idle probe connection after a long TLS benchmark.
                direct.close()
                conn = check_proxy(local) if local else direct
                try:
                    timings = measure(conn, password, mode, count)
                finally:
                    conn.close()
                call(direct, "/ready/rag", expected=503 if mode == "manual" else 200)
                if playwright:
                    browser(port, local, password, mode)
            finally:
                direct.close()
    packages = ["uvicorn", "fastapi", "psycopg"]
    if mode != "manual":
        packages.extend(["torch", "transformers", "sentence-transformers", "faiss-cpu"])
    return {
        "mode": mode,
        "transport": "nginx-local-https" if tls else "uvicorn-local-http",
        "browser_checked": playwright,
        "python": platform.python_version(),
        "platform": platform.system(),
        "versions": {p: version(p) for p in packages},
        "samples_per_route": count,
        "warm_ms": timings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["manual", "rag", "full"], default="manual")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Test the compiled web application in Chromium",
    )
    parser.add_argument(
        "--tls",
        action="store_true",
        help="Exercise the Linux Nginx deployment on loopback",
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="Write a new measurements file without replacing existing data",
    )
    args = parser.parse_args()
    if not 1 <= args.samples <= 100:
        parser.error("--samples must be between 1 and 100")
    report = run(args.mode, args.samples, args.tls, args.browser)
    if args.report:
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
    for name, values in report["warm_ms"].items():
        print(f"{name}  p50 {values['p50']} ms  p95 {values['p95']} ms")
    print("Release checks passed. Disposable schema removed.")


if __name__ == "__main__":
    main()
