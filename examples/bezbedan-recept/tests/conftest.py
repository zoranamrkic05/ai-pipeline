import json
import os
from pathlib import Path

import pytest

from bezbedan_recept.audit import AuditLog
from bezbedan_recept.importer import build_database
from bezbedan_recept.prescription import PrescriptionService
from bezbedan_recept.repository import SQLiteRepository

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DATA = Path(__file__).parent / "fixtures" / "data"
REAL_DB = ROOT / "build" / "ddinter.db"
GOLDEN = Path(__file__).parent / "golden" / "golden_pairs.csv"


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("db") / "fixture.db"
    build_database(FIXTURE_DATA, path)
    return path


@pytest.fixture()
def repo(fixture_db):
    r = SQLiteRepository(fixture_db)
    yield r
    r.close()


@pytest.fixture()
def audit():
    return AuditLog(":memory:")


@pytest.fixture()
def service(repo, audit):
    return PrescriptionService(repo, audit)


def require_real_data():
    """Golden testovi traže pravu DDInter bazu. U CI-ju njen nedostatak je PAD, ne preskakanje –
    inače bismo ponovili OpenEMR grešku (provera postoji, podataka nema)."""
    missing = [p for p in (REAL_DB, GOLDEN) if not p.exists()]
    if missing:
        msg = f"Nedostaju podaci za golden testove: {[str(m) for m in missing]}"
        if os.environ.get("CI"):
            pytest.fail(msg)
        pytest.skip(msg + " (lokalno preskačem; u CI-ju ovo pada)")


@pytest.fixture(scope="session")
def real_service():
    require_real_data()
    return PrescriptionService(SQLiteRepository(REAL_DB), AuditLog(":memory:"))


# ---- prikupljanje rezultata za traceability izveštaj -------------------------

_RESULTS: dict[str, dict] = {}


def pytest_collection_modifyitems(items):
    for item in items:
        reqs = [m.args[0] for m in item.iter_markers("req")]
        _RESULTS[item.nodeid] = {"reqs": reqs, "outcome": "not-run",
                                 "golden": item.get_closest_marker("golden") is not None}


def pytest_runtest_logreport(report):
    entry = _RESULTS.get(report.nodeid)
    if entry is None:
        return
    if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
        entry["outcome"] = "skipped" if report.skipped else report.outcome


def pytest_sessionfinish(session):
    out = ROOT / "build" / "test_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(_RESULTS, indent=2), encoding="utf-8")
