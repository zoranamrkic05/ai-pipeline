"""Konfiguracija projekta koji se proverava (compliance.yaml) i ljudske potvrde (attestations)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from .models import SAFETY_CLASSES, Attestation

CONFIG_NAME = "compliance.yaml"


class ProjectConfigError(ValueError):
    pass


@dataclass
class Project:
    root: Path
    name: str
    safety_class: str
    intended_use: str
    profiles: list[str]
    paths: dict[str, str] = field(default_factory=dict)
    attestations: dict[str, Attestation] = field(default_factory=dict)
    settings: dict = field(default_factory=dict)  # podešavanja provera (npr. obavezni .gitignore unosi)
    raw: dict = field(default_factory=dict)       # ceo compliance.yaml, za provere koje čitaju dodatna polja

    def path(self, key: str) -> Path:
        """Putanja iz 'paths' u compliance.yaml, relativno na koren projekta."""
        if key not in self.paths:
            raise ProjectConfigError(f"{CONFIG_NAME}: 'paths.{key}' nije definisan")
        return self.root / self.paths[key]


def load_project(root: Path | str) -> Project:
    root = Path(root).resolve()
    cfg_path = root / CONFIG_NAME
    if not cfg_path.exists():
        raise ProjectConfigError(f"Nema {CONFIG_NAME} u {root}")
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ProjectConfigError(f"{CONFIG_NAME}: neispravan YAML: {e}") from e

    proj = raw.get("project") or {}
    for key in ("name", "safety_class", "intended_use"):
        if not proj.get(key):
            raise ProjectConfigError(f"{CONFIG_NAME}: 'project.{key}' je obavezan")
    safety_class = str(proj["safety_class"]).upper()
    if safety_class not in SAFETY_CLASSES:
        raise ProjectConfigError(f"{CONFIG_NAME}: safety_class mora biti jedno od {SAFETY_CLASSES}")
    profiles = raw.get("profiles") or []
    if not profiles:
        raise ProjectConfigError(f"{CONFIG_NAME}: izaberi bar jedan profil u 'profiles'")

    paths = raw.get("paths") or {}
    attestations: dict[str, Attestation] = {}
    att_file = paths.get("attestations")
    if att_file:
        attestations = load_attestations(root / att_file)

    return Project(root=root, name=proj["name"], safety_class=safety_class,
                   intended_use=str(proj["intended_use"]).strip(), profiles=list(profiles),
                   paths=paths, attestations=attestations, settings=raw.get("settings") or {}, raw=raw)


def load_attestations(path: Path) -> dict[str, Attestation]:
    """Potvrda bez imena, uloge, datuma ili izjave nije potvrda – to je greška, ne preskakanje."""
    if not path.exists():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    except yaml.YAMLError as e:
        raise ProjectConfigError(f"{path.name}: neispravan YAML: {e}") from e
    if not isinstance(raw, list):
        raise ProjectConfigError(f"{path.name}: očekujem listu potvrda")
    result: dict[str, Attestation] = {}
    for i, a in enumerate(raw):
        missing = [k for k in ("control", "by", "role", "date", "statement") if not a.get(k)]
        if missing:
            raise ProjectConfigError(f"{path.name} potvrda #{i + 1}: nedostaje {missing}")
        d = a["date"]
        if not isinstance(d, date):
            try:
                d = date.fromisoformat(str(d))
            except ValueError as e:
                raise ProjectConfigError(f"{path.name} potvrda #{i + 1}: datum mora biti YYYY-MM-DD") from e
        result[a["control"]] = Attestation(control=a["control"], by=a["by"], role=a["role"],
                                           date=d, statement=str(a["statement"]).strip())
    return result
