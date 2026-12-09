"""Provere koje projekat povezuje sa svojim dokazima kroz compliance.yaml.

1. settings.control_evidence – kontrola je dokazana testovima zahteva projekta:

       control_evidence:
         audit.trail_tested: [REQ-08]
         oversight.human_final_decision: [REQ-03, REQ-06]

   PROŠLO samo ako svaki navedeni zahtev postoji u katalogu, ima bar jedan test i svi njegovi testovi
   prolaze. Framework ne može da pogodi koji test dokazuje „audit trail“ – to izjavljuje projekat,
   a izjava je vidljiva u izveštaju.

2. settings.documents – dokument koji kontrola traži postoji i popunjen je:

       documents:
         docs.dpia: docs/dpia.md

   Provera vidi samo da dokument postoji i da nije prazan šablon; sadržaj potvrđuje čovek
   (zato su sve ove kontrole tipa 'evidence' → POTREBNA POTVRDA).

Nepodešeno mapiranje → NIJE PROVERENO (NotVerified), nikad prolaz.
"""
from __future__ import annotations

import re

from ..evidence import OUTCOME_PASSED, load_test_results, parse_requirements
from ..models import CheckOutcome, NotVerified
from ..project import Project
from ..registry import register

TEST_MAPPED_CHECKS = (
    "audit.trail_tested",
    "audit.immutable",
    "audit.exportable",
    "oversight.human_final_decision",
    "security.access_control_tested",
    "privacy.retention",
    "privacy.subject_rights",
)

DOCUMENT_CHECKS = (
    "docs.development_plan",
    "docs.architecture",
    "docs.problem_resolution",
    "docs.postmarket",
    "docs.privacy_notice",
    "docs.records_of_processing",
    "docs.breach_procedure",
    "docs.dpia",
    "docs.instructions_for_use",
    "privacy.data_inventory",
    "security.encryption_config",
    "security.authentication",
    "ai.data_governance",
)

MIN_DOCUMENT_CHARS = 300
PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME)\b|\[popuniti\]|\[upisati\]|lorem ipsum", re.IGNORECASE)


def _mapping(project: Project, key: str) -> dict:
    value = project.settings.get(key) or {}
    if not isinstance(value, dict):
        raise ValueError(f"compliance.yaml: 'settings.{key}' mora biti mapa")
    return value


def check_by_requirement_tests(project: Project, check_id: str) -> CheckOutcome:
    reqs_for_control = _mapping(project, "control_evidence").get(check_id)
    if not reqs_for_control:
        raise NotVerified(f"Projekat nije povezao '{check_id}' sa zahtevima "
                          f"(settings.control_evidence u compliance.yaml)")
    if isinstance(reqs_for_control, str):
        reqs_for_control = [reqs_for_control]
    catalog, _ = parse_requirements(project)
    results = load_test_results(project)
    details: list[str] = []
    passed_tests = 0
    for rid in reqs_for_control:
        if rid not in catalog:
            details.append(f"{rid}: ne postoji u katalogu zahteva")
            continue
        tests = results.tests_for(rid)
        if not tests:
            details.append(f"{rid}: nema nijedan test")
            continue
        bad = [f"{t} → {o}" for t, o in tests.items() if o != OUTCOME_PASSED]
        details += [f"{rid}: {b}" for b in bad]
        passed_tests += len(tests) - len(bad)
    evidence = [project.paths["requirements"], project.paths["test_results"]]
    if details:
        return CheckOutcome(False, details, evidence)
    return CheckOutcome(True, [f"Dokazano zahtevima {', '.join(reqs_for_control)} "
                               f"({passed_tests} testova prolazi)"], evidence)


def check_document(project: Project, check_id: str) -> CheckOutcome:
    rel = _mapping(project, "documents").get(check_id)
    if not rel:
        raise NotVerified(f"Projekat nije naveo dokument za '{check_id}' (settings.documents u compliance.yaml)")
    path = project.root / rel
    if not path.is_file():
        return CheckOutcome(False, [f"Dokument ne postoji: {rel}"])
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text.strip()) < MIN_DOCUMENT_CHARS:
        return CheckOutcome(False, [f"Dokument {rel} je prekratak ({len(text.strip())} znakova) – verovatno nepopunjen"], [rel])
    m = PLACEHOLDER.search(text)
    if m:
        line = text.count("\n", 0, m.start()) + 1
        return CheckOutcome(False, [f"Dokument {rel} ima nepopunjen deo ('{m.group(0)}', red {line})"], [rel])
    return CheckOutcome(True, [f"Dokument: {rel}"], [rel])


def _bind(fn, check_id):
    return lambda project: fn(project, check_id)


for _id in TEST_MAPPED_CHECKS:
    register(_id)(_bind(check_by_requirement_tests, _id))
for _id in DOCUMENT_CHECKS:
    register(_id)(_bind(check_document, _id))
