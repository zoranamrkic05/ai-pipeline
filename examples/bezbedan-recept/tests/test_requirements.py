"""Testovi ivičnih slučajeva i kliničkih pravila (REQ-01 … REQ-08).

Rade nad sintetičkom bazom iz tests/fixtures (izmišljeni lekovi), pa proveravaju
LOGIKU nezavisno od toga da li su DDInter podaci preuzeti. Medicinsku tačnost
proveravaju golden testovi (test_golden.py).
"""

import sqlite3

import pytest

from bezbedan_recept.importer import build_database
from bezbedan_recept.models import MatchStatus, OverallStatus, PairStatus, Severity
from bezbedan_recept.prescription import PrescriptionBlocked
from bezbedan_recept.repository import DataSourceError, SQLiteRepository

from .conftest import FIXTURE_DATA

req = pytest.mark.req


# ---------------- REQ-01: svaki par ----------------

@req("REQ-01")
def test_every_pair_is_checked(service):
    report = service.check(["Alphazol", "Betacor", "Gammadin", "Deltamin"], user="dr.test")
    assert len(report.pairs) == 6  # 4·3/2
    checked = {frozenset((p.query_a, p.query_b)) for p in report.pairs}
    assert len(checked) == 6


@req("REQ-01")
def test_pair_order_does_not_matter(service):
    ab = service.check(["Alphazol", "Betacor"], user="dr.test").pairs[0]
    ba = service.check(["Betacor", "Alphazol"], user="dr.test").pairs[0]
    assert ab.status == ba.status == PairStatus.INTERACTION
    assert ab.level == ba.level == Severity.MAJOR


@req("REQ-01")
def test_empty_prescription(service):
    report = service.check([], user="dr.test")
    assert report.status == OverallStatus.EMPTY
    assert report.pairs == []
    with pytest.raises(PrescriptionBlocked):
        service.issue([], user="dr.test")


@req("REQ-01")
def test_single_drug_has_no_pairs_but_is_not_called_safe_if_unknown(service):
    report = service.check(["Nepoznatin"], user="dr.test")
    assert report.pairs == []
    assert report.status == OverallStatus.NOT_VERIFIED


@req("REQ-01")
def test_same_drug_twice_is_flagged(service):
    report = service.check(["Alphazol", "Alfa-Pro"], user="dr.test")  # sinonim istog leka
    assert report.pairs[0].status == PairStatus.DUPLICATE


# ---------------- REQ-02: nivo iz baze bez menjanja ----------------

@req("REQ-02")
@pytest.mark.parametrize("a,b,level", [
    ("Alphazol", "Betacor", Severity.MAJOR),
    ("Gammadin", "Alphazol", Severity.MODERATE),
    ("Betacor", "Deltamin", Severity.MINOR),
    ("Etafen", "Thetamol", Severity.MINOR),
])
def test_level_is_taken_verbatim(service, a, b, level):
    pair = service.check([a, b], user="dr.test").pairs[0]
    assert pair.level == level


@req("REQ-02")
def test_unknown_level_is_not_treated_as_minor(service):
    pair = service.check(["Deltamin", "Epsilor"], user="dr.test").pairs[0]
    assert pair.status == PairStatus.INTERACTION
    assert pair.level == Severity.UNKNOWN


@req("REQ-02")
def test_conflicting_levels_keep_most_severe(service):
    # fixture ima Epsilor+Zetavir i kao Moderate i kao Major
    pair = service.check(["Zetavir", "Epsilor"], user="dr.test").pairs[0]
    assert pair.level == Severity.MAJOR


# ---------------- REQ-03: blokada za Major ----------------

@req("REQ-03")
def test_major_blocks_without_justification(service):
    with pytest.raises(PrescriptionBlocked):
        service.issue(["Alphazol", "Betacor"], user="dr.test")
    with pytest.raises(PrescriptionBlocked):
        service.issue(["Alphazol", "Betacor"], user="dr.test", justification="   ")


@req("REQ-03")
def test_major_issued_with_justification(service, audit):
    report = service.issue(["Alphazol", "Betacor"], user="dr.test",
                           justification="Kratkotrajna terapija uz kontrolu INR")
    assert report.status == OverallStatus.BLOCKED_MAJOR
    issued = [e for e in audit.entries() if e["action"] == "issue"]
    assert issued and issued[-1]["justification"] == "Kratkotrajna terapija uz kontrolu INR"


@req("REQ-03")
def test_moderate_does_not_block(service):
    report = service.issue(["Gammadin", "Alphazol"], user="dr.test")
    assert report.status == OverallStatus.INTERACTIONS_FOUND
    assert not report.requires_justification


# ---------------- REQ-04: nepoznat lek nikad "bezbedno" ----------------

@req("REQ-04")
def test_unknown_drug_is_not_verified(service):
    report = service.check(["Alphazol", "Xyzzyqqq"], user="dr.test")
    assert report.pairs[0].status == PairStatus.NOT_VERIFIED
    assert report.status == OverallStatus.NOT_VERIFIED
    assert report.status != OverallStatus.NO_INTERACTIONS_FOUND


@req("REQ-04")
def test_unknown_drug_is_never_reported_as_no_interaction(service):
    report = service.check(["Etafen", "Xyzzyqqq", "Thetamol"], user="dr.test")
    statuses = {frozenset((p.query_a, p.query_b)): p.status for p in report.pairs}
    assert statuses[frozenset(("Etafen", "Xyzzyqqq"))] == PairStatus.NOT_VERIFIED
    assert statuses[frozenset(("Thetamol", "Xyzzyqqq"))] == PairStatus.NOT_VERIFIED
    assert "Xyzzyqqq" in report.unverified_drugs


@req("REQ-04")
def test_unknown_drug_blocks_issue_even_when_other_pairs_have_interactions(service):
    with pytest.raises(PrescriptionBlocked):
        service.issue(["Gammadin", "Alphazol", "Xyzzyqqq"], user="dr.test")


@req("REQ-04")
def test_known_drugs_without_record_say_no_record_not_safe(service):
    pair = service.check(["Etafen", "Alphazol"], user="dr.test").pairs[0]
    assert pair.status == PairStatus.NO_INTERACTION_RECORDED
    assert "verzija" in pair.message  # uvek uz verziju podataka


# ---------------- REQ-05: greška baze zaustavlja proveru ----------------

@req("REQ-05")
def test_missing_database_raises(tmp_path):
    with pytest.raises(DataSourceError):
        SQLiteRepository(tmp_path / "ne_postoji.db")


@req("REQ-05")
def test_broken_database_raises_not_empty_result(tmp_path, audit):
    from bezbedan_recept.prescription import PrescriptionService
    db = tmp_path / "broken.db"
    build_database(FIXTURE_DATA, db)
    con = sqlite3.connect(db)
    con.execute("DROP TABLE ddi")
    con.commit()
    con.close()
    svc = PrescriptionService(SQLiteRepository(db), audit)
    with pytest.raises(DataSourceError):
        svc.check(["Alphazol", "Betacor"], user="dr.test")


@req("REQ-05")
def test_database_without_version_raises(tmp_path):
    db = tmp_path / "nover.db"
    build_database(FIXTURE_DATA, db)
    con = sqlite3.connect(db)
    con.execute("DELETE FROM meta")
    con.commit()
    con.close()
    with pytest.raises(DataSourceError):
        SQLiteRepository(db)


# ---------------- REQ-06: mapiranje naziva ----------------

@req("REQ-06")
@pytest.mark.parametrize("query", ["Alphazol", "alphazol", "ALPHAZOL 400 mg", "Alfa-Pro", "alfa pro tbl"])
def test_exact_and_synonym_are_confirmed(service, query):
    m = service.matcher.match(query)
    assert m.status == MatchStatus.CONFIRMED
    assert m.drug.id == "TST001"


@req("REQ-06")
@pytest.mark.parametrize("query", ["Alphazoll", "Alfazol", "Betakor"])
def test_typo_needs_confirmation(service, query):
    m = service.matcher.match(query)
    assert m.status == MatchStatus.NEEDS_CONFIRMATION
    assert m.drug is None
    assert m.candidates


@req("REQ-06")
def test_unconfirmed_match_is_not_used_for_check(service):
    report = service.check(["Alphazoll", "Betacor"], user="dr.test")
    assert report.pairs[0].status == PairStatus.NOT_VERIFIED


@req("REQ-06")
def test_doctor_confirmation_enables_check(service):
    m = service.matcher.match("Alphazoll")
    chosen = m.candidates[0].id
    assert chosen == "TST001"
    report = service.check([("Alphazoll", chosen), "Betacor"], user="dr.test")
    assert report.pairs[0].level == Severity.MAJOR


@req("REQ-06")
def test_garbage_is_not_found(service):
    assert service.matcher.match("qqqqqq").status == MatchStatus.NOT_FOUND
    assert service.matcher.match("   ").status == MatchStatus.NOT_FOUND


# ---------------- REQ-07: lek-hrana ----------------

@req("REQ-07")
def test_food_interactions_for_each_drug(service):
    report = service.check(["Alphazol", "Gammadin", "Betacor"], user="dr.test")
    assert {f.food for f in report.food["TST001"]} == {"Hrana bogata vitaminom K", "Alkohol"}
    assert [f.food for f in report.food["TST003"]] == ["Grejpfrut"]
    assert report.food["TST002"] == []  # prikazan i lek bez upozorenja


@req("REQ-07")
def test_food_shown_for_single_drug(service):
    report = service.check(["Gammadin"], user="dr.test")
    assert report.food["TST003"]


# ---------------- REQ-08: audit ----------------

@req("REQ-08")
def test_every_check_is_logged(service, audit):
    service.check(["Alphazol", "Betacor"], user="dr.petrovic")
    e = audit.entries()[-1]
    assert e["user"] == "dr.petrovic"
    assert e["action"] == "check"
    assert e["status"] == OverallStatus.BLOCKED_MAJOR.value
    assert e["data_version"].startswith("fixture-v1+")
    assert e["ts"]


@req("REQ-08")
def test_check_without_user_fails(service):
    with pytest.raises(ValueError):
        service.check(["Alphazol"], user="")


@req("REQ-06")
def test_ambiguous_exact_name_needs_confirmation(tmp_path, audit):
    """Dva leka sa istim normalizovanim nazivom (npr. 'Iodide I-123' i 'Iodide I-131')
    ne smeju se tiho razrešiti na prvi."""
    import shutil
    from bezbedan_recept.prescription import PrescriptionService
    data = tmp_path / "data"
    shutil.copytree(FIXTURE_DATA, data)
    with (data / "ddinter" / "ddinter_downloads_code_T.csv").open("a", encoding="utf-8") as fh:
        fh.write("TST010,Radiodin I-123,TST001,Alphazol,Minor\n")
        fh.write("TST011,Radiodin I-131,TST001,Alphazol,Major\n")
    db = tmp_path / "amb.db"
    build_database(data, db)
    svc = PrescriptionService(SQLiteRepository(db), audit)
    m = svc.matcher.match("Radiodin")
    assert m.status == MatchStatus.NEEDS_CONFIRMATION
    assert {c.id for c in m.candidates} == {"TST010", "TST011"}
