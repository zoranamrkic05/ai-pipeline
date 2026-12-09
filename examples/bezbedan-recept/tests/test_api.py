"""Testovi API-ja i ekrana za lekara (REQ-03, REQ-05, REQ-06, REQ-08 … REQ-11).

Rade nad sintetičkom bazom iz tests/fixtures (izmišljeni lekovi) i izmišljenim korisnicima
iz config/demo_users.csv.
"""

import json
import re
import sqlite3
from itertools import product

import pytest
from fastapi.testclient import TestClient

from bezbedan_recept.api import DEFAULT_USERS, STATIC_DIR, USER_FIELDS, create_app, load_users
from bezbedan_recept.audit import AuditLog
from bezbedan_recept.importer import build_database
from bezbedan_recept.models import OverallStatus, PairStatus, Severity
from bezbedan_recept.presentation import FORBIDDEN_TONES, TONES, overall_display, pair_display

from .conftest import FIXTURE_DATA

req = pytest.mark.req

DOCTOR = {"X-Demo-User": "dr.marko"}
NURSE = {"X-Demo-User": "sestra.mila"}

PROTECTED = [
    ("GET", "/api/me", None),
    ("GET", "/api/info", None),
    ("GET", "/api/drugs/match?q=Alphazol", None),
    ("POST", "/api/prescriptions/check", {"items": [{"query": "Alphazol"}]}),
    ("POST", "/api/prescriptions/issue", {"items": [{"query": "Alphazol"}], "justification": "x"}),
    ("GET", "/api/audit", None),
    ("GET", "/api/audit/export", None),
]


def make_client(db_path, tmp_path) -> TestClient:
    return TestClient(create_app(db_path=db_path, audit_path=tmp_path / "audit.db"))


@pytest.fixture()
def client(fixture_db, tmp_path):
    return make_client(fixture_db, tmp_path)


def items(*queries):
    return {"items": [{"query": q} for q in queries]}


def audit_entries(client):
    return client.get("/api/audit", headers=DOCTOR).json()["entries"]


# ---------------- REQ-10: kontrola pristupa ----------------

@req("REQ-10")
@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_request_without_user_is_rejected(client, method, path, body):
    resp = client.request(method, path, json=body)
    assert resp.status_code == 401


@req("REQ-10")
@pytest.mark.parametrize("method,path,body", PROTECTED)
def test_unknown_user_is_rejected(client, method, path, body):
    resp = client.request(method, path, json=body, headers={"X-Demo-User": "neko.nepoznat"})
    assert resp.status_code == 401


@req("REQ-10")
def test_nurse_can_check_but_not_issue(client):
    assert client.post("/api/prescriptions/check", json=items("Gammadin", "Alphazol"),
                       headers=NURSE).status_code == 200
    resp = client.post("/api/prescriptions/issue", json=items("Gammadin", "Alphazol"), headers=NURSE)
    assert resp.status_code == 403
    assert not [e for e in audit_entries(client) if e["action"] == "issue"]


@req("REQ-10")
def test_doctor_can_issue(client):
    resp = client.post("/api/prescriptions/issue", json=items("Gammadin", "Alphazol"), headers=DOCTOR)
    assert resp.status_code == 200
    assert resp.json()["issued_by"] == "dr.marko"


@req("REQ-10")
def test_role_comes_from_user_file_not_from_client(client):
    headers = dict(NURSE, **{"X-Demo-Role": "lekar", "X-Role": "lekar"})
    resp = client.post("/api/prescriptions/issue", json=items("Gammadin", "Alphazol"), headers=headers)
    assert resp.status_code == 403
    assert client.get("/api/me", headers=NURSE).json()["can_issue"] is False


@req("REQ-10")
def test_user_list_is_the_only_anonymous_endpoint(client):
    resp = client.get("/api/demo-users")
    assert resp.status_code == 200
    assert {u["role"] for u in resp.json()["users"]} == {"lekar", "sestra"}


@req("REQ-10")
def test_demo_user_file_has_no_credentials(tmp_path):
    users = load_users(DEFAULT_USERS)
    assert users and {u.role for u in users.values()} <= {"lekar", "sestra"}
    text = DEFAULT_USERS.read_text(encoding="utf-8")
    assert text.splitlines()[0].split(",") == USER_FIELDS
    assert "@" not in text and not re.search(r"\d{6,}", text)  # ni e-mail ni telefon

    extra = tmp_path / "users.csv"
    extra.write_text(",".join(USER_FIELDS + ["token"]) + "\nu1,U,lekar,x\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_users(extra)
    bad_role = tmp_path / "roles.csv"
    bad_role.write_text(",".join(USER_FIELDS) + "\nu1,U,admin\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_users(bad_role)


@req("REQ-10")
@req("REQ-08")
def test_audit_records_identified_user(client):
    client.post("/api/prescriptions/check", json=items("Alphazol", "Betacor"), headers=NURSE)
    entry = audit_entries(client)[0]
    assert entry["user"] == "sestra.mila" and entry["action"] == "check"


# ---------------- REQ-06: približan poklop traži potvrdu ----------------

@req("REQ-06")
def test_match_exact_and_synonym_confirmed(client):
    body = client.get("/api/drugs/match", params={"q": "Alfa-Pro"}, headers=DOCTOR).json()
    assert body["status"] == "CONFIRMED"
    assert body["drug"]["id"] == "TST001"


@req("REQ-06")
def test_approximate_match_returns_candidates_not_a_drug(client):
    body = client.get("/api/drugs/match", params={"q": "Alphazoll"}, headers=DOCTOR).json()
    assert body["status"] == "NEEDS_CONFIRMATION"
    assert body["drug"] is None
    assert body["candidates"][0]["id"] == "TST001"
    assert body["display"]["tone"] == "needs-confirmation"


@req("REQ-06")
def test_unconfirmed_match_is_not_checked(client):
    report = client.post("/api/prescriptions/check", json=items("Alphazoll", "Betacor"), headers=DOCTOR).json()
    assert report["pairs"][0]["status"] == PairStatus.NOT_VERIFIED.value
    assert report["status"] == OverallStatus.NOT_VERIFIED.value
    assert "Alphazoll" in report["unverified_drugs"]


@req("REQ-06")
def test_doctor_confirmation_enables_check(client):
    body = {"items": [{"query": "Alphazoll", "drug_id": "TST001"}, {"query": "Betacor"}]}
    report = client.post("/api/prescriptions/check", json=body, headers=DOCTOR).json()
    assert report["pairs"][0]["level"] == Severity.MAJOR.value
    assert report["status"] == OverallStatus.BLOCKED_MAJOR.value


# ---------------- REQ-03: Major bez obrazloženja se ne izdaje ----------------

@req("REQ-03")
@pytest.mark.parametrize("justification", [None, "", "   "])
def test_major_is_not_issued_without_justification(client, justification):
    body = dict(items("Alphazol", "Betacor"), justification=justification)
    resp = client.post("/api/prescriptions/issue", json=body, headers=DOCTOR)
    assert resp.status_code == 409
    assert "Major" in resp.json()["detail"]
    assert not [e for e in audit_entries(client) if e["action"] == "issue"]


@req("REQ-03")
def test_major_is_issued_with_justification(client):
    body = dict(items("Alphazol", "Betacor"), justification="Kratkotrajna terapija uz kontrolu INR")
    resp = client.post("/api/prescriptions/issue", json=body, headers=DOCTOR)
    assert resp.status_code == 200
    issued = [e for e in audit_entries(client) if e["action"] == "issue"]
    assert issued[0]["justification"] == "Kratkotrajna terapija uz kontrolu INR"


@req("REQ-03")
def test_check_reports_that_justification_is_required(client):
    report = client.post("/api/prescriptions/check", json=items("Alphazol", "Betacor"), headers=DOCTOR).json()
    assert report["requires_justification"] is True
    assert report["display"]["tone"] == "danger"


# ---------------- REQ-05: pad baze nikad nije prazan rezultat ----------------

def _broken_db(tmp_path):
    db = tmp_path / "broken.db"
    build_database(FIXTURE_DATA, db)
    con = sqlite3.connect(db)
    con.execute("DROP TABLE ddi")
    con.commit()
    con.close()
    return db


@req("REQ-05")
def test_broken_database_returns_503_not_empty_result(tmp_path):
    client = make_client(_broken_db(tmp_path), tmp_path)
    resp = client.post("/api/prescriptions/check", json=items("Alphazol", "Betacor"), headers=DOCTOR)
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"] == "DATA_SOURCE_ERROR"
    assert "NIJE izvršena" in body["detail"]
    assert "pairs" not in body and "status" not in body
    assert not [e for e in audit_entries(client) if e["action"] == "check"]


@req("REQ-05")
@pytest.mark.parametrize("method,path,body", [
    ("GET", "/api/info", None),
    ("GET", "/api/drugs/match?q=Alphazol", None),
    ("POST", "/api/prescriptions/check", {"items": [{"query": "Alphazol"}, {"query": "Betacor"}]}),
    ("POST", "/api/prescriptions/issue", {"items": [{"query": "Alphazol"}], "justification": "x"}),
])
def test_missing_database_returns_503(tmp_path, method, path, body):
    client = make_client(tmp_path / "ne_postoji.db", tmp_path)
    resp = client.request(method, path, json=body, headers=DOCTOR)
    assert resp.status_code == 503
    assert resp.json()["error"] == "DATA_SOURCE_ERROR"


# ---------------- REQ-09: prikaz nikad ne sugeriše „bezbedno“ ----------------

@req("REQ-09")
def test_no_status_is_displayed_as_safe():
    shown = [overall_display(s, "v1") for s in OverallStatus]
    shown += [pair_display(s, lvl, "poruka", "v1")
              for s, lvl in product(PairStatus, Severity) if s == PairStatus.INTERACTION]
    shown += [pair_display(s, None, "poruka", "v1") for s in PairStatus if s != PairStatus.INTERACTION]
    for d in shown:
        assert d["tone"] in TONES
        assert d["tone"] not in FORBIDDEN_TONES
        assert "bezbedn" not in d["label"].lower() and "safe" not in d["label"].lower()


@req("REQ-09")
def test_no_record_and_not_verified_look_different_from_interaction(client):
    no_record = client.post("/api/prescriptions/check", json=items("Etafen", "Alphazol"), headers=DOCTOR).json()
    unverified = client.post("/api/prescriptions/check", json=items("Alphazol", "Xyzzyqqq"), headers=DOCTOR).json()
    found = client.post("/api/prescriptions/check", json=items("Gammadin", "Alphazol"), headers=DOCTOR).json()

    nr, nv, fi = no_record["pairs"][0], unverified["pairs"][0], found["pairs"][0]
    assert nr["status"] == PairStatus.NO_INTERACTION_RECORDED.value
    assert nr["display"]["tone"] == "no-record"
    assert no_record["data_version"] in nr["display"]["label"]
    assert "nije potvrda" in nr["display"]["label"]
    assert nv["display"]["tone"] == "unverified" and nv["display"]["label"].startswith("NIJE PROVERENO")
    assert len({nr["display"]["tone"], nv["display"]["tone"], fi["display"]["tone"]}) == 3

    assert no_record["display"]["tone"] == "no-record" and no_record["display"]["verified"] is True
    assert unverified["display"]["tone"] == "unverified" and unverified["display"]["verified"] is False
    assert no_record["data_version"] in no_record["display"]["label"]


@req("REQ-09")
def test_unknown_level_is_not_shown_as_mild(client):
    pair = client.post("/api/prescriptions/check", json=items("Deltamin", "Epsilor"), headers=DOCTOR).json()["pairs"][0]
    assert pair["level"] == "Unknown"
    assert pair["display"]["tone"] == "unknown-level"
    assert pair["display"]["tone"] != pair_display(PairStatus.INTERACTION, Severity.MINOR, "", "v")["tone"]


@req("REQ-09")
def test_data_version_is_available_to_screen(client):
    info = client.get("/api/info", headers=DOCTOR).json()
    assert info["data_version"].startswith("fixture-v1+")


def _is_green(hex_color: str) -> bool:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return g > r + 30 and g > b + 30


@req("REQ-09")
def test_screen_has_no_green_or_safe_marker(client):
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    page = client.get("/")
    assert page.status_code == 200 and "Bezbedan recept" in page.text
    assert client.get("/static/app.js").status_code == 200
    static = css + page.text + (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "green" not in css.lower()
    assert not [c for c in re.findall(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b", css) if _is_green(c)]
    for forbidden in FORBIDDEN_TONES:
        assert f"tone-{forbidden}" not in static
    assert "SAFE" not in static


# ---------------- REQ-11: audit log – pregled i izvoz, bez izmene ----------------

@req("REQ-11")
def test_audit_can_be_viewed(client):
    client.post("/api/prescriptions/check", json=items("Alphazol", "Betacor"), headers=DOCTOR)
    body = client.get("/api/audit", headers=NURSE).json()
    assert body["read_only"] is True and body["count"] == 1
    entry = body["entries"][0]
    assert entry["drugs"] == ["Alphazol", "Betacor"]
    assert entry["result"]["status"] == OverallStatus.BLOCKED_MAJOR.value
    assert entry["data_version"].startswith("fixture-v1+")


@req("REQ-11")
def test_audit_can_be_exported_as_json(client):
    client.post("/api/prescriptions/check", json=items("Gammadin", "Alphazol"), headers=DOCTOR)
    resp = client.get("/api/audit/export", headers=DOCTOR)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["content-disposition"].startswith("attachment;")
    exported = json.loads(resp.content)
    assert exported["exported_by"] == "dr.marko" and exported["count"] == 1
    assert exported["entries"][0]["action"] == "check"
    # i sam izvoz se beleži
    assert audit_entries(client)[0]["action"] == "audit_export"


@req("REQ-11")
@pytest.mark.parametrize("method,path", [
    ("DELETE", "/api/audit"), ("PUT", "/api/audit"), ("PATCH", "/api/audit"), ("POST", "/api/audit"),
    ("DELETE", "/api/audit/1"), ("PUT", "/api/audit/1"), ("DELETE", "/api/audit/export"),
])
def test_audit_cannot_be_changed_through_api(client, method, path):
    client.post("/api/prescriptions/check", json=items("Alphazol", "Betacor"), headers=DOCTOR)
    before = client.get("/api/audit", headers=DOCTOR).json()["entries"]
    resp = client.request(method, path, headers=DOCTOR, json={"status": "X"})
    assert resp.status_code in (404, 405)
    assert client.get("/api/audit", headers=DOCTOR).json()["entries"] == before


@req("REQ-11")
def test_audit_table_rejects_update_and_delete(tmp_path):
    path = tmp_path / "audit.db"
    log = AuditLog(path)
    log.record(user="dr.marko", action="check", drugs=["A"], status="EMPTY", result={}, data_version="v")
    con = sqlite3.connect(path)
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE audit_log SET status='X'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM audit_log")
    con.close()
    assert log.entries()[0]["status"] == "EMPTY"


# ---------------- REQ-08: audit bez podataka koje API ne traži (GDPR čl. 5(1)(c)) ----------------

@req("REQ-08")
def test_api_rejects_fields_it_does_not_need(client):
    body = dict(items("Alphazol"), patient_name="X")
    assert client.post("/api/prescriptions/check", json=body, headers=DOCTOR).status_code == 422
    body = {"items": [{"query": "Alphazol", "note": "X"}]}
    assert client.post("/api/prescriptions/check", json=body, headers=DOCTOR).status_code == 422
    assert audit_entries(client) == []
