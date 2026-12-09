"""Golden testovi: stotine parova sa poznatim nivoom rizika, izvučeni iz sirovih
DDInter CSV fajlova (scripts/generate_golden.py). Kod mora da vrati isti nivo kao baza."""

import csv

import pytest

from bezbedan_recept.models import PairStatus

from .conftest import GOLDEN


def _load():
    if not GOLDEN.exists():
        return []
    with GOLDEN.open(encoding="utf-8") as fh:
        lines = [ln for ln in fh if not ln.startswith("#")]
    return list(csv.DictReader(lines))


CASES = _load()


@pytest.mark.golden
@pytest.mark.req("REQ-01")
@pytest.mark.req("REQ-02")
@pytest.mark.req("REQ-04")
def test_golden_pairs(real_service):
    assert CASES, "golden_pairs.csv je prazan"
    failures = []
    for c in CASES:
        report = real_service.check([(c["name_a"], c["id_a"]), (c["name_b"], c["id_b"])], user="ci-golden")
        pair = report.pairs[0]
        if c["expected_level"] == "NONE":
            ok = pair.status == PairStatus.NO_INTERACTION_RECORDED
            got = pair.status.value
        else:
            ok = pair.status == PairStatus.INTERACTION and pair.level.value == c["expected_level"]
            got = pair.level.value if pair.level else pair.status.value
        if not ok:
            failures.append(f"{c['name_a']} + {c['name_b']}: očekivano {c['expected_level']}, dobijeno {got}")
    assert not failures, f"{len(failures)}/{len(CASES)} golden parova ne odgovara bazi:\n" + "\n".join(failures[:25])


@pytest.mark.golden
@pytest.mark.req("REQ-06")
def test_golden_exact_names_resolve(real_service):
    """Svaki generički naziv iz golden skupa mora da se prepozna kao TAČNO taj lek (isti DDInter ID)."""
    names = {(c["name_a"], c["id_a"]) for c in CASES} | {(c["name_b"], c["id_b"]) for c in CASES}
    bad = []
    for name, drug_id in sorted(names):
        m = real_service.matcher.match(name)
        if m.status.value != "CONFIRMED" or m.drug.id != drug_id:
            got = m.drug.id if m.drug else m.status.value
            bad.append(f"{name} (očekivano {drug_id}, dobijeno {got})")
    assert not bad, f"Nisu prepoznati: {bad[:20]}"


@pytest.mark.golden
@pytest.mark.req("REQ-03")
@pytest.mark.req("REQ-07")
def test_demo_scenario_warfarin_ibuprofen(real_service):
    """Demo iz predloga: Farin (varfarin) + Brufen (ibuprofen) -> Major, blokada, savet o vitaminu K.
    Očekivani nivo je uzet iz predloga projekta – ako ga DDInter ne potvrđuje, test to otkriva."""
    report = real_service.check(["Farin", "Brufen 400"], user="ci-golden")
    assert [m.status.value for m in report.matches] == ["CONFIRMED", "CONFIRMED"]
    assert report.pairs[0].level is not None and report.pairs[0].level.value == "Major"
    assert report.requires_justification
    warfarin_id = report.matches[0].drug.id
    assert any("vitamin" in f.food.lower() for f in report.food[warfarin_id])
