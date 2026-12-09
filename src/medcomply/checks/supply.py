"""SOUP / spoljne biblioteke (IEC 62304 8.1.2, 7.1.3; FDA §524B), konfiguracija (8.1) i release (5.8).

Podržani su Python projekti (pyproject.toml + zaključan spisak verzija). Lock fajl pravi
`medcomply lock <projekat>` iz instaliranog okruženja.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from ..evidence import EvidenceError, git
from ..models import CheckOutcome, NotVerified
from ..project import Project
from ..registry import register
from .traceability import _listed

DEFAULT_LOCKFILE = "requirements.lock"
DEFAULT_CHANGELOG = "CHANGELOG.md"
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?==([^\s;#]+)")
_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _soup_settings(project: Project) -> dict:
    s = project.settings.get("soup") or {}
    if not isinstance(s, dict):
        raise ValueError("compliance.yaml: 'settings.soup' mora biti mapa")
    return s


def lockfile_path(project: Project) -> Path:
    return project.root / _soup_settings(project).get("lockfile", DEFAULT_LOCKFILE)


def read_pyproject(project: Project) -> dict:
    path = project.root / "pyproject.toml"
    if not path.exists():
        raise NotVerified("Projekat nema pyproject.toml – SOUP provere za sada podržavaju Python projekte")
    return tomllib.loads(path.read_text(encoding="utf-8"))


def direct_dependencies(project: Project) -> list[str]:
    deps = read_pyproject(project).get("project", {}).get("dependencies", [])
    return [normalize(m.group(1)) for d in deps if (m := _NAME.match(d))]


def read_lock(path: Path) -> tuple[dict[str, str], list[str]]:
    """(paket → verzija, redovi koji nisu zaključani na tačnu verziju)."""
    pins: dict[str, str] = {}
    loose: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        m = _PIN.match(line)
        if m:
            pins[normalize(m.group(1))] = m.group(3)
        else:
            loose.append(line)
    return pins, loose


@register("soup.inventory")
def soup_inventory(project: Project) -> CheckOutcome:
    """Svaka zavisnost je identifikovana nazivom i TAČNOM verzijom (SBOM)."""
    direct = direct_dependencies(project)
    lock = lockfile_path(project)
    rel = lock.relative_to(project.root).as_posix()
    if not lock.exists():
        return CheckOutcome(False, [f"Nema zaključanog spiska verzija ({rel}); napravi ga: medcomply lock <projekat>"])
    pins, loose = read_lock(lock)
    missing = [d for d in direct if d not in pins]
    details = _listed(missing, "Direktna zavisnost nije u lock fajlu: ") + _listed(loose, "Verzija nije tačno zaključana: ")
    if details:
        return CheckOutcome(False, details, [rel, "pyproject.toml"])
    return CheckOutcome(True, [f"{len(pins)} paketa sa tačnom verzijom ({len(direct)} direktnih)"], [rel, "pyproject.toml"])


@register("soup.vulnerabilities")
def soup_vulnerabilities(project: Project) -> CheckOutcome:
    """Zaključane verzije se proveravaju pip-audit-om prema javnoj bazi ranjivosti (PyPI/OSV)."""
    lock = lockfile_path(project)
    rel = lock.relative_to(project.root).as_posix()
    if not lock.exists():
        return CheckOutcome(False, [f"Nema lock fajla ({rel}) – nema šta da se proveri"])
    cmd = [sys.executable, "-m", "pip_audit", "-r", str(lock), "--no-deps", "--disable-pip",
           "--format", "json", "--progress-spinner", "off"]
    try:
        env = {**os.environ, "PYTHONUTF8": "1"}
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=300,
                             check=False, env=env)
    except subprocess.TimeoutExpired as e:
        raise EvidenceError("pip-audit nije završio za 5 minuta") from e
    if "No module named pip_audit" in out.stderr:
        raise EvidenceError("pip-audit nije instaliran (pip install -e \".[dev]\")")
    try:
        report = json.loads(out.stdout)
    except json.JSONDecodeError as e:
        raise EvidenceError(f"pip-audit nije vratio izveštaj: {out.stderr.strip()[:300]}") from e
    deps = report.get("dependencies", [])
    vulns = [f"{d['name']} {d['version']}: {v['id']}" + (f" (ispravka: {', '.join(v['fix_versions'])})"
                                                         if v.get("fix_versions") else "")
             for d in deps for v in d.get("vulns", [])]
    skipped = [f"{d['name']}: {d['skip_reason']}" for d in deps if d.get("skip_reason")]
    evidence = [rel, "pip-audit (PyPI/OSV)"]
    if vulns:
        return CheckOutcome(False, _listed(vulns, "Ranjivost: ") + _listed(skipped, "Nije provereno: "), evidence)
    if skipped:
        return CheckOutcome(False, _listed(skipped, "Nije provereno: "), evidence)
    return CheckOutcome(True, [f"{len(deps)} paketa provereno, nema poznatih ranjivosti"], evidence)


@register("config.version_control")
def version_control(project: Project) -> CheckOutcome:
    """Projekat je u git-u, nema fajlova van kontrole verzija, a build je ponovljiv (lock fajl)."""
    try:
        git(project, "rev-parse", "--is-inside-work-tree")
    except EvidenceError:
        return CheckOutcome(False, ["Projekat nije pod kontrolom verzija (git)"])
    status = git(project, "status", "--porcelain", "--untracked-files=all", "--", ".")
    untracked = [line[3:] for line in status.splitlines() if line.startswith("??")]
    details = _listed(untracked, "Fajl nije pod kontrolom verzija: ")
    lock = lockfile_path(project)
    if not lock.exists():
        details.append(f"Nema lock fajla ({lock.name}) – build nije ponovljiv")
    if details:
        return CheckOutcome(False, details, ["git status"])
    head = git(project, "rev-parse", "--short", "HEAD").strip()
    return CheckOutcome(True, [f"Sve pod git-om (HEAD {head}), verzije zaključane u {lock.name}"], ["git status", lock.name])


@register("release.versioned")
def release_versioned(project: Project) -> CheckOutcome:
    """Verzija iz pyproject.toml ima unos u CHANGELOG-u sa odeljkom o poznatim anomalijama (5.8.2–5.8.4)."""
    version = read_pyproject(project).get("project", {}).get("version")
    if not version:
        return CheckOutcome(False, ["pyproject.toml nema 'project.version'"])
    rel = (project.settings.get("release") or {}).get("changelog", DEFAULT_CHANGELOG)
    path = project.root / rel
    if not path.exists():
        return CheckOutcome(False, [f"Nema {rel} za verziju {version}"])
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^#+\s*\[?{re.escape(version)}\]?.*$", text, re.MULTILINE)
    if not m:
        return CheckOutcome(False, [f"{rel} nema unos za verziju {version}"], [rel])
    nxt = re.search(r"^#{1,2}\s*\[?\d+\.\d+", text[m.end():], re.MULTILINE)
    entry = text[m.end(): m.end() + nxt.start()] if nxt else text[m.end():]
    if not re.search(r"poznate anomalije|known anomalies|poznati problemi", entry, re.IGNORECASE):
        return CheckOutcome(False, [f"Unos za {version} nema odeljak 'Poznate anomalije'"], [rel])
    return CheckOutcome(True, [f"Verzija {version} dokumentovana u {rel}, sa poznatim anomalijama"], [rel])
