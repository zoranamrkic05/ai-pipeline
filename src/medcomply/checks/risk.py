"""Upravljanje rizikom (ISO 14971 4.4, 5.4, 5.5, 7.1, 7.2)."""
from __future__ import annotations

import re

from ..evidence import OUTCOME_PASSED, load_test_results, parse_requirements, parse_risks, risk_threshold
from ..models import CheckOutcome
from ..project import Project
from ..registry import register
from .traceability import _listed

PLAN_HEADING = re.compile(r"^#+\s*Plan\b", re.IGNORECASE | re.MULTILINE)


@register("risk.plan")
def risk_plan(project: Project) -> CheckOutcome:
    """Postoji odeljak 'Plan…' u fajlu rizika i definisan prag prihvatljivosti. Sadržaj potvrđuje čovek."""
    path = project.path("risks")
    if not path.exists():
        return CheckOutcome(False, [f"Fajl sa rizicima ne postoji: {project.paths['risks']}"])
    threshold = risk_threshold(project)
    if not PLAN_HEADING.search(path.read_text(encoding="utf-8")):
        return CheckOutcome(False, ["Fajl sa rizicima nema odeljak 'Plan upravljanja rizikom'"], [project.paths["risks"]])
    return CheckOutcome(True, [f"Plan postoji; prag prihvatljivosti R = S × P ≥ {threshold}"], [project.paths["risks"]])


@register("risk.hazards_identified")
def hazards_identified(project: Project) -> CheckOutcome:
    risks, problems = parse_risks(project)
    evidence = [project.paths["risks"]]
    if not risks:
        return CheckOutcome(False, ["Nijedna opasnost nije identifikovana"] + problems, evidence)
    if problems:
        return CheckOutcome(False, problems, evidence)
    return CheckOutcome(True, [f"{len(risks)} opasnosti, svaka sa ozbiljnošću i verovatnoćom"], evidence)


@register("risk.controls_defined")
def controls_defined(project: Project) -> CheckOutcome:
    """Neprihvatljiv rizik ima meru (postojeći zahtev), a preostali rizik je ispod praga."""
    risks, problems = parse_risks(project)
    if problems:
        return CheckOutcome(False, ["Analiza rizika je neispravna:"] + problems, [project.paths["risks"]])
    reqs, _ = parse_requirements(project)
    threshold = risk_threshold(project)
    details: list[str] = []
    for r in risks:
        unknown = [c for c in r.controls if c not in reqs]
        if unknown:
            details.append(f"{r.id}: mera navodi nepostojeći zahtev {', '.join(unknown)}")
        if r.score >= threshold:
            if not r.controls:
                details.append(f"{r.id}: rizik {r.score} ≥ {threshold} bez mere kontrole")
            elif r.residual_score is None:
                details.append(f"{r.id}: nije procenjen preostali rizik")
            elif r.residual_score >= threshold:
                details.append(f"{r.id}: preostali rizik {r.residual_score} je i dalje ≥ {threshold}")
    evidence = [project.paths["risks"], project.paths["requirements"]]
    if details:
        return CheckOutcome(False, details, evidence)
    high = sum(1 for r in risks if r.score >= threshold)
    return CheckOutcome(True, [f"{high} neprihvatljivih rizika, svi sa merom i preostalim rizikom < {threshold}"], evidence)


@register("risk.controls_verified")
def controls_verified(project: Project) -> CheckOutcome:
    """Svaka mera (zahtev) ima testove i svi prolaze."""
    risks, problems = parse_risks(project)
    if problems:
        return CheckOutcome(False, ["Analiza rizika je neispravna:"] + problems, [project.paths["risks"]])
    results = load_test_results(project)
    controls = sorted({c for r in risks for c in r.controls})
    details: list[str] = []
    for rid in controls:
        tests = results.tests_for(rid)
        if not tests:
            details.append(f"{rid}: mera nema nijedan test")
            continue
        bad = [f"{t} → {o}" for t, o in tests.items() if o != OUTCOME_PASSED]
        details += _listed(bad, f"{rid}: ")
    evidence = [project.paths["risks"], project.paths["test_results"]]
    if details:
        return CheckOutcome(False, details, evidence)
    return CheckOutcome(True, [f"Svih {len(controls)} mera ima testove koji prolaze"], evidence)
