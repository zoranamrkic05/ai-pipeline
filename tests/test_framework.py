"""Testovi frameworka: profili, konfiguracija projekta, engine i statusi."""
import re
from datetime import date
from pathlib import Path

import pytest

from medcomply.engine import evaluate
from medcomply.models import CheckOutcome, Control, Profile, Severity, Status, Verification
from medcomply.profiles import ProfileError, available_profiles, load_profile, parse_profile
from medcomply.project import ProjectConfigError, load_project
from medcomply.registry import registered_checks

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "bezbedan-recept"
EXPECTED_PROFILES = {"iec62304", "iso14971", "gdpr", "hipaa", "fda-part11", "ai-sdlc", "eu-ai-act"}


# ---- profili --------------------------------------------------------------------------------

def test_all_builtin_profiles_load():
    assert EXPECTED_PROFILES <= set(available_profiles())
    for pid in available_profiles():
        p = load_profile(pid)
        assert p.id == pid, "ID profila mora odgovarati imenu fajla"
        assert p.controls


def test_control_ids_unique_across_profiles():
    seen = {}
    for pid in available_profiles():
        for c in load_profile(pid).controls:
            assert c.id not in seen, f"{c.id} je i u {seen[c.id]} i u {pid}"
            seen[c.id] = pid


def test_every_control_cites_clause_and_check_id_format():
    for pid in available_profiles():
        for c in load_profile(pid).controls:
            assert c.clause.strip()
            if c.check:
                assert re.fullmatch(r"[a-z]+\.[a-z_]+", c.check), c.check


def test_registered_checks_are_used_by_some_profile():
    """Provera koju nijedan profil ne koristi je mrtav kod (ili greška u ID-ju)."""
    from medcomply.registry import load_builtin_checks
    load_builtin_checks()
    used = {c.check for pid in available_profiles() for c in load_profile(pid).controls if c.check}
    assert set(registered_checks()) <= used


def _raw(**control):
    base = {"id": "X-1", "clause": "1", "title": "t", "description": "d",
            "severity": "critical", "verification": "automated", "check": "a.b"}
    base.update(control)
    return {"profile": {"id": "x", "name": "X", "source": "s", "scope": "s"}, "controls": [base]}


@pytest.mark.parametrize("bad", [
    {"clause": ""},                                   # bez člana standarda
    {"severity": "low"},                              # nepoznata ozbiljnost
    {"verification": "maybe"},                        # nepoznat način provere
    {"check": None},                                  # automated bez provere
    {"safety_classes": ["D"]},                        # nepostojeća klasa
])
def test_invalid_profile_is_an_error(bad):
    with pytest.raises(ProfileError):
        parse_profile(_raw(**bad))


def test_duplicate_control_id_is_an_error():
    raw = _raw()
    raw["controls"].append(dict(raw["controls"][0]))
    with pytest.raises(ProfileError):
        parse_profile(raw)


def test_unknown_profile_is_an_error():
    with pytest.raises(ProfileError):
        load_profile("ne-postoji")


# ---- projekat -------------------------------------------------------------------------------

def test_example_project_config_loads():
    p = load_project(EXAMPLE)
    assert p.safety_class == "C"
    assert set(p.profiles) <= set(available_profiles())
    assert p.path("requirements").exists()


def _write_project(tmp_path, body, attestations=None):
    (tmp_path / "compliance.yaml").write_text(body, encoding="utf-8")
    if attestations is not None:
        (tmp_path / "att.yaml").write_text(attestations, encoding="utf-8")
    return tmp_path


BASE = """
project: {name: T, safety_class: B, intended_use: test}
profiles: [gdpr]
paths: {attestations: att.yaml}
"""


def test_missing_safety_class_is_an_error(tmp_path):
    _write_project(tmp_path, "project: {name: T, intended_use: x}\nprofiles: [gdpr]\n")
    with pytest.raises(ProjectConfigError):
        load_project(tmp_path)


def test_incomplete_attestation_is_an_error(tmp_path):
    _write_project(tmp_path, BASE, "- control: GDPR-37-DPO\n  by: Ana\n  date: 2026-12-10\n")
    with pytest.raises(ProjectConfigError):
        load_project(tmp_path)


# ---- engine: nikad "u redu" bez dokaza --------------------------------------------------------

def _control(verification, check="x.check", severity=Severity.CRITICAL, classes=("A", "B", "C")):
    return Control(id="T-1", profile="t", clause="1", title="t", description="d",
                   severity=severity, verification=verification, check=check, safety_classes=classes)


def _run(tmp_path, control, lookup, attestations=None):
    _write_project(tmp_path, BASE, attestations or "[]")
    project = load_project(tmp_path)
    profile = Profile(id="t", name="T", source="s", scope="s", controls=(control,))
    return evaluate(project, [profile], lookup=lookup).results[0]


def test_unimplemented_check_is_not_verified(tmp_path):
    r = _run(tmp_path, _control(Verification.AUTOMATED), lookup=lambda _id: None)
    assert r.status is Status.NOT_VERIFIED
    assert not r.blocking


def test_passing_check_is_pass(tmp_path):
    r = _run(tmp_path, _control(Verification.AUTOMATED), lookup=lambda _id: lambda p: CheckOutcome(True))
    assert r.status is Status.PASS


def test_failing_critical_check_blocks(tmp_path):
    r = _run(tmp_path, _control(Verification.AUTOMATED),
             lookup=lambda _id: lambda p: CheckOutcome(False, ["tajna u config.py"]))
    assert r.status is Status.FAIL and r.blocking


def test_crashing_check_is_error_not_pass(tmp_path):
    def boom(project):
        raise RuntimeError("nema fajla")
    r = _run(tmp_path, _control(Verification.AUTOMATED), lookup=lambda _id: boom)
    assert r.status is Status.ERROR and r.blocking


def test_evidence_without_attestation_needs_attestation(tmp_path):
    r = _run(tmp_path, _control(Verification.EVIDENCE), lookup=lambda _id: lambda p: CheckOutcome(True))
    assert r.status is Status.NEEDS_ATTESTATION


def test_attestation_control(tmp_path):
    c = _control(Verification.ATTESTATION, check=None)
    assert _run(tmp_path, c, lookup=lambda _id: None).status is Status.NEEDS_ATTESTATION
    att = "- control: T-1\n  by: Ana\n  role: DPO\n  date: 2026-12-10\n  statement: Potvrđujem.\n"
    r = _run(tmp_path, c, lookup=lambda _id: None, attestations=att)
    assert r.status is Status.ATTESTED
    assert r.attestation.by == "Ana" and r.attestation.date == date(2026, 12, 10)


def test_control_outside_safety_class_not_applicable(tmp_path):
    r = _run(tmp_path, _control(Verification.AUTOMATED, classes=("C",)), lookup=lambda _id: None)
    assert r.status is Status.NOT_APPLICABLE


def test_example_report_never_claims_ok_without_evidence():
    """Dok provere nisu implementirane, nijedna automatska kontrola primera ne sme biti PASS."""
    report = evaluate(load_project(EXAMPLE))
    implemented = set(registered_checks())
    for r in report.results:
        if r.status is Status.PASS:
            assert r.control.check in implemented
