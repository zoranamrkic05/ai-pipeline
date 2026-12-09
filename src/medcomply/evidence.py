"""Čitanje dokaza iz projekta: katalog zahteva, oznake u kodu, rezultati testova, rizici, git istorija.

Framework ne zavisi od jezika projekta: rezultati testova se čitaju iz ugovorenog JSON fajla
(paths.test_results), koji svaki projekat proizvodi iz svog test alata:

    {"meta":  {"generated_at": ISO-8601, "commit": sha, "run_by": "...", "data_version": "...", ...},
     "tests": {"<test id>": {"reqs": ["REQ-01"], "outcome": "passed|failed|skipped|error|not-run",
                             "golden": true|false}}}

Nedostajući ili neispravan dokaz je greška (EvidenceError), nikad prazan rezultat.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .project import Project

DEFAULT_REQ_PATTERN = r"REQ-\d+"
DEFAULT_CHANGE_REF_PATTERN = r"REQ-\d+|RISK-\d+|#\d+"
SOURCE_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".cs", ".go", ".rb", ".php",
                   ".sql", ".c", ".cpp", ".h", ".swift", ".rs"}
OUTCOME_PASSED = "passed"


class EvidenceError(RuntimeError):
    pass


# ---- zahtevi --------------------------------------------------------------------------------

@dataclass(frozen=True)
class Requirement:
    id: str
    text: str
    acceptance: str


def req_pattern(project: Project) -> re.Pattern:
    return re.compile(project.settings.get("requirement_id_pattern", DEFAULT_REQ_PATTERN))


def _table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and line.endswith("|"):
            rows.append([c.strip() for c in line.strip("|").split("|")])
    return rows


def parse_requirements(project: Project) -> tuple[dict[str, Requirement], list[str]]:
    """Vraća (zahtevi po ID-u, problemi). Zahtev je red tabele čija prva ćelija je ID zahteva."""
    path = project.path("requirements")
    if not path.exists():
        raise EvidenceError(f"Katalog zahteva ne postoji: {path}")
    pattern = req_pattern(project)
    reqs: dict[str, Requirement] = {}
    problems: list[str] = []
    for cells in _table_rows(path.read_text(encoding="utf-8")):
        if not cells or not pattern.fullmatch(cells[0]):
            continue
        rid = cells[0]
        if rid in reqs:
            problems.append(f"{rid}: dupli ID u katalogu")
            continue
        text = cells[1] if len(cells) > 1 else ""
        acceptance = cells[2] if len(cells) > 2 else ""
        if not text:
            problems.append(f"{rid}: nema opisa zahteva")
        if not acceptance:
            problems.append(f"{rid}: nema kriterijuma prihvatanja")
        reqs[rid] = Requirement(rid, text, acceptance)
    return reqs, problems


# ---- oznake zahteva u kodu ----------------------------------------------------------------------

def scan_code_tags(project: Project) -> dict[str, list[str]]:
    """ID zahteva → lista 'fajl:linija' u izvornom kodu (paths.source)."""
    src = project.path("source")
    if not src.is_dir():
        raise EvidenceError(f"Folder sa kodom ne postoji: {src}")
    pattern = req_pattern(project)
    tags: dict[str, list[str]] = {}
    for f in sorted(src.rglob("*")):
        if not f.is_file() or f.suffix not in SOURCE_SUFFIXES:
            continue
        rel = f.relative_to(project.root).as_posix()
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for rid in set(pattern.findall(line)):
                tags.setdefault(rid, []).append(f"{rel}:{n}")
    return tags


# ---- rezultati testova --------------------------------------------------------------------------

@dataclass
class TestResults:
    meta: dict
    tests: dict[str, dict]
    path: Path

    def tests_for(self, rid: str) -> dict[str, str]:
        return {tid: t.get("outcome", "not-run") for tid, t in self.tests.items() if rid in t.get("reqs", [])}


def load_test_results(project: Project) -> TestResults:
    path = project.path("test_results")
    if not path.exists():
        raise EvidenceError(f"Nema rezultata testova ({path}) – testovi nisu pokrenuti pre provere")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise EvidenceError(f"{path.name}: neispravan JSON: {e}") from e
    if not isinstance(raw, dict) or "tests" not in raw or not isinstance(raw["tests"], dict):
        raise EvidenceError(f"{path.name}: očekujem ključeve 'meta' i 'tests' (vidi medcomply/evidence.py)")
    return TestResults(meta=raw.get("meta") or {}, tests=raw["tests"], path=path)


# ---- rizici (ISO 14971) -------------------------------------------------------------------------

@dataclass
class Risk:
    id: str
    hazard: str
    harm: str
    severity: int
    probability: int
    controls: list[str] = field(default_factory=list)
    residual_probability: int | None = None

    @property
    def score(self) -> int:
        return self.severity * self.probability

    @property
    def residual_score(self) -> int | None:
        return None if self.residual_probability is None else self.severity * self.residual_probability


RISK_ID = re.compile(r"RISK-\d+")


def parse_risks(project: Project) -> tuple[list[Risk], list[str]]:
    """Tabela u paths.risks: ID | Opasnost | Sekvenca → šteta | S | P | Mere (ID-jevi zahteva) | P posle mera."""
    path = project.path("risks")
    if not path.exists():
        raise EvidenceError(f"Fajl sa rizicima ne postoji: {path}")
    pattern = req_pattern(project)
    risks: list[Risk] = []
    problems: list[str] = []
    seen: set[str] = set()
    for cells in _table_rows(path.read_text(encoding="utf-8")):
        if not cells or not RISK_ID.fullmatch(cells[0]):
            continue
        rid = cells[0]
        if rid in seen:
            problems.append(f"{rid}: dupli ID")
            continue
        seen.add(rid)
        if len(cells) < 7:
            problems.append(f"{rid}: očekujem 7 kolona, ima {len(cells)}")
            continue
        try:
            s, p = int(cells[3]), int(cells[4])
            pr = int(cells[6]) if cells[6] not in ("", "-", "—") else None
        except ValueError:
            problems.append(f"{rid}: ozbiljnost i verovatnoća moraju biti brojevi 1–5")
            continue
        for name, v in (("ozbiljnost", s), ("verovatnoća", p), ("verovatnoća posle mera", pr)):
            if v is not None and not 1 <= v <= 5:
                problems.append(f"{rid}: {name} mora biti 1–5, a je {v}")
        if not cells[1] or not cells[2]:
            problems.append(f"{rid}: nedostaje opis opasnosti ili štete")
        risks.append(Risk(rid, cells[1], cells[2], s, p, pattern.findall(cells[5]), pr))
    return risks, problems


def risk_threshold(project: Project) -> int:
    value = project.settings.get("risk_acceptance_threshold")
    if not isinstance(value, int) or value < 1:
        raise EvidenceError("compliance.yaml: 'settings.risk_acceptance_threshold' mora biti pozitivan ceo broj")
    return value


# ---- git istorija ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Commit:
    sha: str
    author: str
    date: str
    message: str

    @property
    def subject(self) -> str:
        return self.message.splitlines()[0] if self.message else ""


def git(project: Project, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(project.root), *args], capture_output=True,
                             text=True, encoding="utf-8", check=False)
    except FileNotFoundError as e:
        raise EvidenceError("git nije instaliran") from e
    if out.returncode != 0:
        raise EvidenceError(f"git {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout


def project_commits(project: Project) -> tuple[list[Commit], str | None]:
    """Commitovi koji menjaju projekat, od tačke usvajanja (settings.traceability_since) ili od prvog.

    Vraća (commitovi, baseline). Ako baseline nije u istoriji (npr. plitak clone u CI-ju), to je greška."""
    since = project.settings.get("traceability_since")
    rev = "HEAD"
    if since:
        git(project, "cat-file", "-e", f"{since}^{{commit}}")  # baca EvidenceError ako ne postoji
        rev = f"{since}..HEAD"
    # merge commitovi ne donose nov kod (spajaju već proverene commitove) → ne proveravaju se
    raw = git(project, "log", "--no-merges", "--format=%H%x1f%an%x1f%aI%x1f%B%x1e", rev, "--", ".")
    commits = []
    for rec in raw.split("\x1e"):
        rec = rec.strip("\n")
        if not rec:
            continue
        sha, author, date, message = rec.split("\x1f", 3)
        commits.append(Commit(sha, author, date, message.strip()))
    return commits, since


def change_ref_pattern(project: Project) -> re.Pattern:
    return re.compile(project.settings.get("change_reference_pattern", DEFAULT_CHANGE_REF_PATTERN))


# ---- traceability matrica -------------------------------------------------------------------------

@dataclass
class MatrixRow:
    requirement: Requirement
    code: list[str]
    tests: dict[str, str]
    risks: list[str]

    @property
    def verified(self) -> bool:
        return bool(self.tests) and all(o == OUTCOME_PASSED for o in self.tests.values())


def build_matrix(project: Project) -> list[MatrixRow]:
    """Zahtev → kod → test → rezultat → rizik. Delovi koji ne postoje u projektu ostaju prazni
    samo ako putanja nije konfigurisana; konfigurisan a nedostajući dokaz je greška."""
    reqs, _ = parse_requirements(project)
    code = scan_code_tags(project) if "source" in project.paths else {}
    results = load_test_results(project) if "test_results" in project.paths else None
    risks_by_req: dict[str, list[str]] = {}
    if "risks" in project.paths:
        for r in parse_risks(project)[0]:
            for rid in r.controls:
                risks_by_req.setdefault(rid, []).append(r.id)
    return [MatrixRow(req, code.get(rid, []), results.tests_for(rid) if results else {},
                      risks_by_req.get(rid, []))
            for rid, req in reqs.items()]
