"""Run online migrations and the same HTTP contract on SQLite or a private PG schema."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from backend.app.analysis import Analyzer, Unavailable
from backend.app.auth import create_user
from backend.app.main import create_app
from backend.app.models import RefreshSession, User
from backend.app.schemas import Registration
from ml.inference.intent import Result, load_model, verify

URL = os.getenv("TEST_DATABASE_URL")
API = "/api/v1"
TICKET = {"subject": "Delivery", "description": "Help me track my order"}
PASSWORD = secrets.token_urlsafe(24)


def migrate(engine, revision="head"):
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if revision == "base":
            command.downgrade(config, revision)
        else:
            command.upgrade(config, revision)


@pytest.fixture
def engine(tmp_path):
    if URL:
        assert URL.startswith("postgresql+psycopg://")
        schema = "test_" + uuid4().hex
        parent = create_engine(URL)
        with parent.begin() as connection:
            connection.execute(CreateSchema(schema))
        db = create_engine(URL, connect_args={"options": f"-csearch_path={schema}"})
    else:
        db = create_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}")
    try:
        migrate(db)
        yield db
    finally:
        db.dispose()
        if URL:
            with parent.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            parent.dispose()


def details(name):
    return {"name": name, "email": f"{name}@example.org", "password": PASSWORD}


def account(client, name):
    data = details(name)
    data.pop("name")
    response = client.post(API + "/auth/login", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def header(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


def signup(client, name):
    response = client.post(API + "/auth/register", json=details(name))
    assert response.status_code == 201, response.text
    return header(account(client, name))


def new_ticket(client, customer):
    response = client.post(API + "/tickets", headers=customer, json=TICKET)
    assert response.status_code == 201, response.text
    return API + "/tickets/" + str(response.json()["id"])


@pytest.fixture
def client(engine):
    with Session(engine) as db:
        create_user(db, Registration(**details("admin")), "admin")
    app = create_app(
        engine=engine,
        secret=secrets.token_hex(32),
        loader=lambda: lambda _: Result("track_order", 0.98),
    )
    with TestClient(app) as http:
        yield http


def agent(client, admin, name="agent", department="Orders"):
    options = client.get(API + "/admin/departments", headers=admin).json()
    dept = next(x["id"] for x in options if x["name"] == department)
    created = client.post(
        API + "/admin/agents",
        headers=admin,
        json={**details(name), "department_id": dept},
    )
    assert created.status_code == 201, created.text
    return header(account(client, name)), created.json()["id"]


def test_schema_roundtrip(engine):
    assert "tickets" in inspect(engine).get_table_names()
    migrate(engine, "base")
    assert "tickets" not in inspect(engine).get_table_names()
    migrate(engine)
    assert "ticket_reviews" in inspect(engine).get_table_names()


def test_session_lifecycle(client, engine):
    assert client.get("/ready").status_code == 200
    assert client.get(API + "/auth/me").status_code == 401
    invalid = client.post(
        API + "/auth/register", json={**details("alice"), "role": "admin"}
    )
    assert invalid.status_code == 422 and PASSWORD not in invalid.text
    signup(client, "alice")
    assert client.post(API + "/auth/register", json=details("alice")).status_code == 409
    assert (
        client.post(
            API + "/auth/login",
            json={"email": "alice@example.org", "password": PASSWORD + "X"},
        ).status_code
        == 401
    )
    pair = account(client, "alice")
    with Session(engine) as db:
        user = db.scalar(select(User).where(User.email == "alice@example.org"))
        assert user.password_hash.startswith("$argon2id$")
        assert (
            pair["refresh_token"]
            not in db.scalars(select(RefreshSession.token_hash)).all()
        )
    previous = header(pair)
    assert client.get(API + "/auth/me", headers=previous).json()["role"] == "customer"
    payload = {"refresh_token": pair["refresh_token"]}
    refreshed = client.post(API + "/auth/refresh", json=payload)
    assert (
        refreshed.status_code == 200
        and refreshed.json()["refresh_token"] != pair["refresh_token"]
    )
    assert client.post(API + "/auth/refresh", json=payload).status_code == 401
    assert client.get(API + "/auth/me", headers=previous).status_code == 401
    current = header(refreshed.json())
    assert client.post(API + "/auth/logout", headers=current).status_code == 204
    assert client.get(API + "/auth/me", headers=current).status_code == 401
    assert (
        client.post(
            API + "/auth/refresh",
            json={"refresh_token": refreshed.json()["refresh_token"]},
        ).status_code
        == 401
    )


def test_workflow(client):
    exercise_workflow(client)


@pytest.mark.skipif(
    os.getenv("RUN_MODEL_TESTS") != "1", reason="Requires pinned local model files"
)
def test_checkpoint_workflow(engine):
    with Session(engine) as db:
        create_user(db, Registration(**details("admin")), "admin")
    app = create_app(engine=engine, secret=secrets.token_hex(32), loader=load_model)
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 200
        exercise_workflow(client)
        admin = header(account(client, "admin"))
        for prompt, reason in [
            ("I want to delete my account", "sensitive"),
            ("order " * 150, "truncated"),
            ("I would like to track the delivery of my order", "low_confidence"),
        ]:
            result = client.post(
                API + "/ai/predict", headers=admin, json={"message": prompt}
            )
            assert result.json()["escalation_reason"] == reason


def exercise_workflow(client):
    admin = header(account(client, "admin"))
    owner = signup(client, "buyer")
    staff, staff_id = agent(client, admin)
    ticket = new_ticket(client, owner)
    assert (
        client.get(ticket, headers=staff).json()["prediction"]["intent"]
        == "track_order"
    )
    assert (
        client.post(
            ticket + "/review", headers=staff, json={"intent": "track_order"}
        ).status_code
        == 403
    )
    claim = client.post(ticket + "/assign", headers=staff, json={"agent_id": staff_id})
    assert claim.status_code == 200, claim.text
    assert claim.json()["status"] == "in_review"
    assert (
        client.post(ticket + "/feedback", headers=owner, json={"rating": 4}).status_code
        == 409
    )
    assert client.post(ticket + "/resolve", headers=staff).status_code == 409
    assert client.delete(ticket, headers=admin).status_code == 409
    msg = {"message": "Please check again"}
    assert client.post(ticket + "/messages", headers=owner, json=msg).status_code == 201
    assert client.post(ticket + "/messages", headers=staff, json=msg).status_code == 403
    assert (
        client.patch(ticket, headers=staff, json={"priority": "high"}).json()[
            "priority"
        ]
        == "high"
    )
    assert (
        client.post(
            ticket + "/review", headers=staff, json={"intent": "invalid"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            ticket + "/review", headers=staff, json={"intent": "change_order"}
        ).status_code
        == 201
    )
    reviewed = client.get(ticket, headers=staff).json()
    assert (
        reviewed["prediction"]["intent"] == "track_order"
        and reviewed["review"]["intent"] == "change_order"
    )
    assert (
        len(client.get(API + "/tickets?intent=change_order", headers=staff).json()) == 1
    )
    assert client.get(API + "/analytics/tickets", headers=staff).json() == [
        {"intent": "change_order", "priority": "high", "count": 1}
    ]
    drafts = ticket + "/drafts"
    first = client.post(
        drafts, headers=staff, json={"message": "Private draft"}
    ).json()["id"]
    second = client.post(drafts, headers=staff, json={"message": "Erase this"}).json()[
        "id"
    ]
    public = client.get(ticket, headers=owner)
    assert "Private draft" not in public.text
    assert set(public.json()).isdisjoint(
        {
            "drafts",
            "prediction",
            "reason",
            "review",
            "assigned_agent_id",
            "priority",
            "analysis",
        }
    )
    assert client.post(f"{drafts}/{first}/reject", headers=staff).status_code == 200
    assert client.post(f"{drafts}/{first}/approve", headers=staff).status_code == 409
    approved = f"{drafts}/{second}/approve"
    assert client.post(approved, headers=owner).status_code == 403
    assert (
        client.post(
            approved, headers=staff, json={"message": "Edited answer"}
        ).status_code
        == 200
    )
    assert client.post(approved, headers=staff).status_code == 409
    messages = client.get(ticket, headers=owner).json()["messages"]
    assert [m["message"] for m in messages] == ["Please check again", "Edited answer"]
    assert (
        client.post(ticket + "/resolve", headers=staff).json()["status"] == "resolved"
    )
    assert client.post(ticket + "/escalate", headers=staff).status_code == 409
    assert client.post(ticket + "/messages", headers=owner, json=msg).status_code == 409
    rating = {"rating": 4, "comments": "Helpful"}
    assert (
        client.post(ticket + "/feedback", headers=owner, json=rating).status_code == 201
    )
    assert (
        client.post(ticket + "/feedback", headers=owner, json=rating).status_code == 409
    )
    assert client.get(ticket, headers=owner).json()["feedback"] == rating
    assert client.delete(ticket, headers=staff).status_code == 403
    assert client.delete(ticket, headers=admin).status_code == 204
    assert client.get(ticket, headers=owner).status_code == 404


def test_visibility_and_deactivation(client):
    owner = signup(client, "alice")
    other = signup(client, "bruno")
    admin = header(account(client, "admin"))
    first, agent_id = agent(client, admin)
    second, another_id = agent(client, admin, "second")
    outside, wrong_id = agent(client, admin, "outside", "Billing")
    ticket = new_ticket(client, owner)
    for viewer in (other, outside):
        assert client.get(ticket, headers=viewer).status_code == 404
        assert client.get(API + "/tickets", headers=viewer).json() == []
    assert (
        client.post(
            ticket + "/messages", headers=other, json={"message": "private"}
        ).status_code
        == 404
    )
    assert client.get(API + "/analytics/overview", headers=outside).json()["total"] == 0
    assert (
        client.get(API + "/tickets?priority=normal", headers=owner).status_code == 403
    )
    assert client.get(API + "/admin/users", headers=first).status_code == 403
    assert (
        client.post(
            ticket + "/assign", headers=admin, json={"agent_id": wrong_id}
        ).status_code
        == 422
    )
    assert (
        client.post(
            ticket + "/assign", headers=first, json={"agent_id": another_id}
        ).status_code
        == 403
    )
    assert (
        client.post(
            ticket + "/assign", headers=first, json={"agent_id": agent_id}
        ).status_code
        == 200
    )
    assert client.get(ticket, headers=second).status_code == 404
    path = API + f"/admin/users/{agent_id}"
    disable = {"is_active": False}
    assert client.patch(path, headers=admin, json=disable).status_code == 409
    assert (
        client.post(ticket + "/escalate", headers=first).json()["status"] == "escalated"
    )
    assert client.patch(path, headers=admin, json=disable).status_code == 200
    assert client.get(ticket, headers=first).status_code == 401
    assert (
        client.patch(path, headers=admin, json={"is_active": True}).status_code == 200
    )
    assert client.get(ticket, headers=first).status_code == 401


def test_idempotency_and_validation(client):
    owner = signup(client, "alice")
    path = API + "/tickets"
    headers = {**owner, "Idempotency-Key": "once"}
    initial = client.post(path, headers=headers, json=TICKET)
    repeated = client.post(path, headers=headers, json=TICKET)
    assert initial.status_code == 201 and repeated.status_code == 200
    assert initial.json() == repeated.json()
    assert (
        client.post(
            path, headers=headers, json={**TICKET, "subject": "Another"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            path, headers=owner, json={**TICKET, "description": "   "}
        ).status_code
        == 422
    )
    assert client.post(path, headers=owner, content=b"z" * 33000).status_code == 413
    assert client.get(path + "?limit=101", headers=owner).status_code == 422
    assert (
        client.get(path + "?q=deliv&sort=oldest&limit=1", headers=owner).json()[0][
            "subject"
        ]
        == "Delivery"
    )
    assert client.get(path + "?offset=1", headers=owner).json() == []
    assert initial.headers["cache-control"] == "no-store"
    assert initial.headers["x-request-id"]


def test_staff_tools(client):
    admin = header(account(client, "admin"))
    owner = signup(client, "buyer")
    assert (
        client.post(
            API + "/ai/predict", headers=owner, json={"message": "track"}
        ).status_code
        == 403
    )
    for path in ["/models", "/models/distilbert/metrics", "/evaluation/results"]:
        assert client.get(API + path, headers=owner).status_code == 403
        assert client.get(API + path, headers=admin).status_code == 200
    assert (
        client.post(
            API + "/ai/predict", headers=admin, json={"message": "track"}
        ).json()["confidence"]
        == 0.98
    )
    team = client.post(
        API + "/admin/departments", headers=admin, json={"name": "Fulfillment"}
    ).json()
    path = API + "/admin/routing/track_order"
    mapping = {"department_id": team["id"], "enabled": True}
    assert client.put(path, headers=admin, json=mapping).status_code == 200
    ticket = new_ticket(client, owner)
    assert client.get(ticket, headers=admin).json()["department_id"] == team["id"]
    assert (
        client.put(path, headers=admin, json={**mapping, "enabled": False}).status_code
        == 200
    )
    another = new_ticket(client, owner)
    assert client.get(another, headers=admin).json()["reason"] == "routing_disabled"


@pytest.mark.parametrize(
    ("result", "reason"),
    [
        (Result("track_order", 0.69), "low_confidence"),
        (Result("recover_password", 0.99), "sensitive"),
        (Result("track_order", 0.99, True), "truncated"),
    ],
)
def test_escalation(client, result, reason):
    client.app.state.analyzer.predict = lambda text: result
    admin = header(account(client, "admin"))
    ticket = new_ticket(client, signup(client, "alice"))
    item = client.get(ticket, headers=admin).json()
    assert item["status"] == "escalated" and item["reason"] == reason


def test_unavailable_model_and_recovery(engine):
    def unavailable():
        raise FileNotFoundError("private path")

    with TestClient(
        create_app(engine=engine, secret=secrets.token_hex(32), loader=unavailable)
    ) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        with Session(engine) as db:
            create_user(db, Registration(**details("admin")), "admin")
        admin = header(account(client, "admin"))
        ticket = new_ticket(client, signup(client, "alice"))
        saved = client.get(ticket, headers=admin).json()
        assert (
            saved["description"] == TICKET["description"]
            and saved["analysis"] == "failed"
        )
        assert saved["status"] == "escalated" and saved["prediction"] is None
        client.app.state.analyzer.predict = lambda text: Result("track_order", 0.98)
        assert (
            client.post(ticket + "/retry", headers=admin).json()["analysis"]
            == "complete"
        )
        assert client.post(ticket + "/retry", headers=admin).status_code == 409


def test_timeout_does_not_release_worker():
    release = Event()

    def slow(text):
        release.wait(2)
        return Result("track_order", 0.9)

    service = Analyzer(slow, 0.01)
    try:
        with pytest.raises(Unavailable):
            service.analyze("a")
        assert not service.slot.acquire(blocking=False)
    finally:
        release.set()
        service.close()


def test_artifact_and_secret_guard(tmp_path):
    path = tmp_path / "checkpoint"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        verify(path, "0" * 64)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        create_app(secret="short")


@pytest.mark.skipif(not URL, reason="Requires PostgreSQL row locks")
def test_concurrent_rotation_and_claim(client):
    admin = header(account(client, "admin"))
    actors = [agent(client, admin, name) for name in ("first", "second")]
    ticket = new_ticket(client, signup(client, "alice"))
    payload = {"refresh_token": account(client, "alice")["refresh_token"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: client.post(API + "/auth/refresh", json=payload).status_code,
                range(2),
            )
        )
        assert sorted(results) == [200, 401]
        claims = list(
            pool.map(
                lambda a: (
                    client.post(
                        ticket + "/assign", headers=a[0], json={"agent_id": a[1]}
                    ).status_code
                ),
                actors,
            )
        )
        assert sorted(claims) == [200, 404]


def test_draft_scope_and_transfer(client):
    owner = signup(client, "zoe")
    admin = header(account(client, "admin"))
    staff, staff_id = agent(client, admin)
    first = new_ticket(client, owner)
    second = new_ticket(client, owner)
    for ticket in (first, second):
        assert (
            client.post(
                ticket + "/assign", headers=staff, json={"agent_id": staff_id}
            ).status_code
            == 200
        )
    draft = client.post(
        first + "/drafts", headers=staff, json={"message": "Private"}
    ).json()
    assert (
        client.post(
            second + f"/drafts/{draft['id']}/approve", headers=staff
        ).status_code
        == 404
    )
    departments = client.get(API + "/admin/departments", headers=admin).json()
    change = {
        "department_id": next(d["id"] for d in departments if d["name"] == "Billing")
    }
    assert client.patch(first, headers=staff, json=change).status_code == 403
    assert (
        client.patch(first, headers=admin, json=change).json()["assigned_agent_id"]
        is None
    )
    assert client.get(first, headers=staff).status_code == 404
    assert client.get(first, headers=owner).json()["messages"] == []


def test_pending_ticket_is_durable_and_private(client, engine):
    from backend.app.models import Ticket

    owner = signup(client, "mail")
    support, _ = agent(client, header(account(client, "admin")), "support", "Support")
    started = Event()
    release = Event()

    def blocking(text):
        started.set()
        release.wait(4)
        return Result("track_order", 0.97)

    client.app.state.analyzer.predict = blocking
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(new_ticket, client, owner)
        try:
            assert started.wait(3)
            with Session(engine) as db:
                assert db.scalar(select(Ticket.analysis)) == "pending"
            assert client.get(API + "/tickets", headers=support).json() == []
        finally:
            release.set()
        assert task.result().startswith(API + "/tickets/")


def test_prediction_failure_is_redacted(client, caplog):
    def broken(text):
        raise ValueError("private-inference-value")

    client.app.state.analyzer.predict = broken
    admin = header(account(client, "admin"))
    failed = client.post(
        API + "/ai/predict", headers=admin, json={"message": "sensitive-input"}
    )
    assert failed.status_code == 503
    assert "private-inference-value" not in failed.text + caplog.text
    assert "sensitive-input" not in caplog.text
    assert PASSWORD not in caplog.text
    ticket = new_ticket(client, signup(client, "buyer"))
    assert client.get(ticket, headers=admin).json()["analysis"] == "failed"


def test_access_tamper_expiry_and_scoped_reporting(client):
    import jwt

    auth = signup(client, "alice")
    token = auth["Authorization"].split()[1]
    claims = jwt.decode(
        token, client.app.state.secret, algorithms=["HS256"], audience="support"
    )
    claims["exp"] = claims["iat"] - 1
    expired = jwt.encode(claims, client.app.state.secret, algorithm="HS256")
    for value in [expired, token + "NOT-A-SIGNATURE", "invalid"]:
        assert (
            client.get(
                API + "/auth/me", headers={"Authorization": "Bearer " + value}
            ).status_code
            == 401
        )
    assert client.get(API + "/analytics/tickets", headers=auth).status_code == 403
    admin = header(account(client, "admin"))
    assert client.get(API + "/analytics/tickets", headers=admin).json() == []
    assert client.get(API + "/analytics/overview", headers=admin).json() == {
        "total": 0,
        "by_status": {},
    }
    assert client.get(API + "/models/unknown/metrics", headers=admin).status_code == 404
    response = client.get("/openapi.json")
    assert response.status_code == 200
    create = response.json()["paths"][API + "/tickets"]["post"]
    assert create["security"] and "422" in create["responses"]


def test_missing_migration_and_stale_recovery(client, engine):
    from datetime import UTC, datetime, timedelta

    from backend.app.models import Department, Ticket

    admin = header(account(client, "admin"))
    owner = signup(client, "alice")
    with Session(engine) as db:
        customer_id = client.get(API + "/auth/me", headers=owner).json()["id"]
        dept = db.scalar(select(Department.id).where(Department.name == "Support"))
        row = Ticket(customer_id=customer_id, department_id=dept, **TICKET)
        db.add(row)
        db.flush()
        retry_path = API + f"/tickets/{row.id}/retry"
        db.commit()
        assert client.post(retry_path, headers=admin).status_code == 409
        row.updated_at = datetime.now(UTC) - timedelta(minutes=3)
        db.commit()
    assert client.post(retry_path, headers=admin).json()["analysis"] == "complete"
    migrate(engine, "base")
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503


def test_probe_profiles_and_security_headers(client):
    assert client.get("/ready/core").status_code == 200
    assert client.get("/ready/rag").status_code == 503
    client.app.state.analyzer.predict = None
    assert client.get("/ready/core").status_code == 200
    assert client.get("/ready").status_code == 503
    requests = [
        client.get("/health"),
        client.get(API + "/tickets", headers={"Origin": "https://example.net"}),
        client.post(API + "/tickets", content=b"A" * 32769),
    ]
    assert [r.status_code for r in requests] == [200, 401, 413]
    for req in requests:
        assert req.headers["cache-control"] == "no-store"
        assert req.headers["x-content-type-options"] == "nosniff"
        assert req.headers["x-frame-options"] == "DENY"
        assert req.headers["referrer-policy"] == "no-referrer"
        assert "access-control-allow-origin" not in req.headers
    assert len({r.headers["x-request-id"] for r in requests}) == 3


def test_auth_capacity_is_released(client):
    from backend.app.auth import hash_slot

    with hash_slot(), hash_slot():
        res = client.post(API + "/auth/register", json=details("limited"))
        assert res.status_code == 503 and res.headers["retry-after"] == "2"
        assert res.json()["error"]["code"] == "auth_busy"
    signup(client, "limited")


def test_internal_error_is_redacted(client, caplog):
    import logging

    @client.app.get("/simulated-failure")
    def fail():
        raise RuntimeError("private internal detail")

    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        response = client.get(
            "/simulated-failure?value=private-query",
            headers={"Authorization": "Bearer private-auth"},
        )
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error"}}
    assert response.headers["x-request-id"] in caplog.text
    for value in ("private internal detail", "private-query", "private-auth"):
        assert value not in caplog.text + response.text


def test_required_token_claims(client):
    import jwt

    token = signup(client, "missing")["Authorization"].split()[1]
    key = client.app.state.secret
    claims = jwt.decode(token, key, algorithms=["HS256"], audience="support")
    for field in ["exp", "iat", "sub", "sid"]:
        stripped = jwt.encode(
            {k: v for k, v in claims.items() if k != field}, key, algorithm="HS256"
        )
        assert (
            client.get(
                API + "/auth/me", headers={"Authorization": "Bearer " + stripped}
            ).status_code
            == 401
        )
