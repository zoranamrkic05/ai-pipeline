"""Traceability (IEC 62304 5.1.1, 5.2, 5.5, 5.7, 8.2.4) i poreklo AI koda (ai-sdlc)."""
from __future__ import annotations

import re
from pathlib import Path

from ..evidence import change_ref_pattern, load_test_results, parse_requirements, project_commits, scan_code_tags
from ..models import CheckOutcome
from ..project import Project
from ..registry import register

MAX_LISTED = 10


def _listed(items: list[str], prefix: str) -> list[str]:
    out = [f"{prefix}{i}" for i in items[:MAX_LISTED]]
    if len(items) > MAX_LISTED:
        out.append(f"… i još {len(items) - MAX_LISTED}")
    return out


@register("project.safety_class")
def safety_class(project: Project) -> CheckOutcome:
    rationale = str((project.raw.get("project") or {}).get("safety_class_rationale") or "").strip()
    if not rationale:
        return CheckOutcome(False, [f"Klasa {project.safety_class} nema obrazloženje "
                                    "('project.safety_class_rationale' u compliance.yaml)"])
    return CheckOutcome(True, [f"Klasa {project.safety_class}: {rationale}"], ["compliance.yaml"])


@register("requirements.documented")
def requirements_documented(project: Project) -> CheckOutcome:
    reqs, problems = parse_requirements(project)
    evidence = [project.paths["requirements"]]
    if not reqs:
        return CheckOutcome(False, ["Katalog nema nijedan zahtev sa ID-jem"], evidence)
    if problems:
        return CheckOutcome(False, problems, evidence)
    return CheckOutcome(True, [f"{len(reqs)} zahteva, svaki sa kriterijumom prihvatanja"], evidence)


@register("trace.requirement_has_test")
def requirement_has_test(project: Project) -> CheckOutcome:
    reqs, _ = parse_requirements(project)
    results = load_test_results(project)
    missing = [rid for rid in reqs if not results.tests_for(rid)]
    evidence = [project.paths["requirements"], project.paths["test_results"]]
    if missing:
        return CheckOutcome(False, _listed(missing, "Zahtev bez testa: "), evidence)
    return CheckOutcome(True, [f"Svih {len(reqs)} zahteva ima bar jedan test"], evidence)


@register("trace.test_has_requirement")
def test_has_requirement(project: Project) -> CheckOutcome:
    reqs, _ = parse_requirements(project)
    results = load_test_results(project)
    untagged = [tid for tid, t in results.tests.items() if not t.get("reqs")]
    unknown = sorted({r for t in results.tests.values() for r in t.get("reqs", []) if r not in reqs})
    details = _listed(untagged, "Test bez zahteva: ") + _listed(unknown, "Test navodi nepostojeći zahtev: ")
    evidence = [project.paths["test_results"]]
    if details:
        return CheckOutcome(False, details, evidence)
    return CheckOutcome(True, [f"Svih {len(results.tests)} testova je vezano za postojeći zahtev"], evidence)


@register("trace.code_tagged")
def code_tagged(project: Project) -> CheckOutcome:
    reqs, _ = parse_requirements(project)
    tags = scan_code_tags(project)
    no_code = [rid for rid in reqs if rid not in tags]
    unknown = [f"{rid} ({tags[rid][0]})" for rid in sorted(tags) if rid not in reqs]
    details = _listed(no_code, "Zahtev bez oznake u kodu: ") + _listed(unknown, "Oznaka za nepostojeći zahtev: ")
    evidence = [project.paths["source"]]
    if details:
        return CheckOutcome(False, details, evidence)
    return CheckOutcome(True, [f"Svih {len(reqs)} zahteva je označeno u kodu "
                               f"({sum(len(v) for v in tags.values())} oznaka)"], evidence)


@register("trace.commit_references")
def commit_references(project: Project) -> CheckOutcome:
    commits, since = project_commits(project)
    pattern = change_ref_pattern(project)
    scope = f"od {since[:7]} (usvajanje frameworka)" if since else "od prvog commita"
    bad = [f"{c.sha[:7]} {c.subject}" for c in commits if not pattern.search(c.message)]
    if bad:
        return CheckOutcome(False, [f"Proverava se {scope}; commit bez reference na zahtev/rizik/problem:"]
                            + _listed(bad, "  "), ["git log"])
    return CheckOutcome(True, [f"{len(commits)} commitova {scope}, svi navode zahtev/rizik/problem"], ["git log"])


AI_COAUTHOR = re.compile(r"^Co-Authored-By:.*\b(claude|gpt|openai|copilot|gemini|cursor|codex|llm)\b",
                         re.IGNORECASE | re.MULTILINE)
NO_AI = re.compile(r"^AI-Assisted:\s*(no|ne|none)\s*$", re.IGNORECASE | re.MULTILINE)


@register("ai.provenance")
def ai_provenance(project: Project) -> CheckOutcome:
    """Svaki commit mora da izjavi poreklo: AI co-author trailer ili 'AI-Assisted: no'.
    Bez izjave se ne zna ko je pisao kod – to se ne pretpostavlja."""
    commits, since = project_commits(project)
    ai = [c for c in commits if AI_COAUTHOR.search(c.message)]
    human = [c for c in commits if NO_AI.search(c.message)]
    undeclared = [f"{c.sha[:7]} {c.subject}" for c in commits if c not in ai and c not in human]
    summary = f"{len(ai)} commitova uz AI, {len(human)} bez AI"
    if undeclared:
        return CheckOutcome(False, [summary, "Commit bez izjave o poreklu (Co-Authored-By: <AI model> "
                                             "ili 'AI-Assisted: no'):"] + _listed(undeclared, "  "), ["git log"])
    return CheckOutcome(True, [summary + "; svi commitovi izjavljuju poreklo"], ["git log"])


RULE_FILES = ("CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md", ".cursorrules")


@register("ai.project_rules")
def ai_project_rules(project: Project) -> CheckOutcome:
    """Pravila za AI asistenta u projektu ili u nekom roditeljskom folderu do korena repoa."""
    folder: Path = project.root
    top = Path(project.root.anchor)
    while True:
        for name in RULE_FILES:
            f = folder / name
            if f.is_file() and f.stat().st_size > 0:
                return CheckOutcome(True, [f"Pravila za AI: {name} u folderu '{folder.name or folder}'"], [str(f)])
        if (folder / ".git").exists() or folder == top:
            break
        folder = folder.parent
    return CheckOutcome(False, [f"Nema fajla sa pravilima za AI asistenta ({', '.join(RULE_FILES)})"])
