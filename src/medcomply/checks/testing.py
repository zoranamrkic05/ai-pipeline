"""Testovi i zapisi testova (IEC 62304 5.6, 5.7, 5.7.5; Part 11 §11.10(a)) i provera prema bazi znanja (ISO 14971 7.2)."""
from __future__ import annotations

from ..evidence import OUTCOME_PASSED, EvidenceError, git, load_test_results
from ..models import CheckOutcome
from ..project import Project
from ..registry import register
from .traceability import _listed

REQUIRED_META = ("generated_at", "commit", "run_by")


def _head(project: Project) -> str | None:
    try:
        return git(project, "rev-parse", "HEAD").strip()
    except EvidenceError:
        return None  # projekat van git-a: zastarelost se ne može proveriti, što se navodi u detaljima


@register("tests.passing")
def tests_passing(project: Project) -> CheckOutcome:
    """Svi testovi prolaze; preskočen ili nepokrenut test nije prolaz; rezultati moraju biti za trenutni commit."""
    results = load_test_results(project)
    evidence = [project.paths["test_results"]]
    if not results.tests:
        return CheckOutcome(False, ["Nema nijednog testa u rezultatima"], evidence)
    not_passed = [f"{tid} → {t.get('outcome', 'not-run')}" for tid, t in results.tests.items()
                  if t.get("outcome") != OUTCOME_PASSED]
    details = _listed(not_passed, "Nije prošao: ")
    head = _head(project)
    commit = results.meta.get("commit")
    if head is None:
        details.append("Projekat nije u git-u: ne može se proveriti da su rezultati za trenutni kod")
    elif commit != head:
        details.append(f"Rezultati su za commit {str(commit)[:7]}, a trenutni je {head[:7]} – ponovo pokreni testove")
    if not_passed or (head is not None and commit != head):
        return CheckOutcome(False, details, evidence)
    note = " (radni direktorijum je imao izmene koje nisu commitovane)" if results.meta.get("dirty") else ""
    return CheckOutcome(True, [f"Svih {len(results.tests)} testova prolazi za commit {head[:7] if head else '?'}{note}"]
                        + details, evidence)


@register("tests.records")
def tests_records(project: Project) -> CheckOutcome:
    """IEC 62304 5.7.5: zapis sadrži rezultat, verziju softvera, vreme i ko je pokrenuo."""
    results = load_test_results(project)
    required = list(REQUIRED_META) + list(project.settings.get("test_record_fields", []))
    missing = [k for k in required if not results.meta.get(k)]
    evidence = [project.paths["test_results"]]
    if missing:
        return CheckOutcome(False, [f"Zapis testova nema: {', '.join(missing)}"], evidence)
    m = results.meta
    return CheckOutcome(True, [f"Pokrenuo {m['run_by']}, {m['generated_at']}, commit {str(m['commit'])[:7]}"
                               + (f", podaci {m['data_version']}" if m.get("data_version") else "")], evidence)


@register("knowledge.golden_tests")
def golden_tests(project: Project) -> CheckOutcome:
    """Golden testovi prema bazi znanja postoje, pokrenuti su i prolaze (preskakanje je pad)."""
    kb = project.path("knowledge_base_tests")
    if not kb.exists():
        return CheckOutcome(False, [f"Testovi prema bazi znanja ne postoje: {project.paths['knowledge_base_tests']}"])
    results = load_test_results(project)
    golden = {tid: t.get("outcome") for tid, t in results.tests.items() if t.get("golden")}
    evidence = [project.paths["knowledge_base_tests"], project.paths["test_results"]]
    if not golden:
        return CheckOutcome(False, ["Nijedan golden test nije pokrenut (nedostaju podaci baze znanja?)"], evidence)
    bad = [f"{tid} → {o}" for tid, o in golden.items() if o != OUTCOME_PASSED]
    if bad:
        return CheckOutcome(False, _listed(bad, "Golden test nije prošao: "), evidence)
    dv = results.meta.get("data_version")
    return CheckOutcome(True, [f"{len(golden)} golden testova prolazi" + (f" (podaci {dv})" if dv else "")], evidence)
