"""Deployment checks and the reproducible demo must leave no data behind."""

import json
import os
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import create_engine, inspect

from scripts.release_demo import isolated_database


def test_demo_rejects_an_unsupported_database():
    with pytest.raises(ValueError, match="PostgreSQL"), isolated_database("sqlite://"):
        pytest.fail("Incompatible database should never be used")


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL"
)
def test_demo_cleanup_after_failure():
    url = os.environ["TEST_DATABASE_URL"]
    db = create_engine(url)
    try:
        with (
            pytest.raises(RuntimeError, match="simulated interruption"),
            isolated_database(url) as demo,
        ):
            with demo.connect() as conn:
                name = conn.exec_driver_sql("select current_schema()").scalar_one()
                assert name.startswith("demo_")
                assert (
                    conn.exec_driver_sql(
                        "select count(*) from routing_rules"
                    ).scalar_one()
                    == 27
                )
            raise RuntimeError("simulated interruption")
        assert name not in inspect(db).get_schema_names()
    finally:
        db.dispose()


def test_summary_matches_latency_samples():
    report = json.loads(
        (
            Path(__file__).resolve().parents[1] / "docs/release-latency.v1.json"
        ).read_text()
    )
    assert report["mode"] == "full" and report["transport"] == "nginx-local-https"
    assert report["browser_checked"]
    assert set(report["warm_ms"]) == {"queue", "overview", "predict", "policy"}
    for record in report["warm_ms"].values():
        samples = record["samples"]
        assert len(samples) == report["samples_per_route"] and min(samples) > 0
        for p in (50, 95):
            assert record[f"p{p}"] == pytest.approx(
                np.percentile(samples, p), abs=0.006
            )
