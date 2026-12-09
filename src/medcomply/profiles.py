"""Učitavanje i validacija regulatornih profila (src/medcomply/profiles/*.yaml).

Neispravan profil je greška (ProfileError), nikad se tiho ne preskače: kontrola koja se ne učita
bila bi kontrola koja se ne proverava."""
from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml

from .models import SAFETY_CLASSES, Control, Profile, Severity, Verification


class ProfileError(ValueError):
    pass


_REQUIRED = ("id", "clause", "title", "description", "severity", "verification")


def builtin_profile_dir() -> Path:
    return Path(str(resources.files("medcomply") / "profiles"))


def available_profiles(profile_dir: Path | None = None) -> list[str]:
    d = profile_dir or builtin_profile_dir()
    return sorted(p.stem for p in d.glob("*.yaml"))


def load_profile(profile_id: str, profile_dir: Path | None = None) -> Profile:
    path = (profile_dir or builtin_profile_dir()) / f"{profile_id}.yaml"
    if not path.exists():
        raise ProfileError(f"Profil '{profile_id}' ne postoji. Dostupni: {available_profiles(profile_dir)}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ProfileError(f"{path.name}: neispravan YAML: {e}") from e
    return parse_profile(raw, source_name=path.name)


def parse_profile(raw: dict, source_name: str = "<profil>") -> Profile:
    if not isinstance(raw, dict) or "profile" not in raw or "controls" not in raw:
        raise ProfileError(f"{source_name}: očekujem ključeve 'profile' i 'controls'")
    meta = raw["profile"]
    for key in ("id", "name", "source", "scope"):
        if not meta.get(key):
            raise ProfileError(f"{source_name}: profil nema '{key}'")
    pid = meta["id"]

    controls: list[Control] = []
    seen: set[str] = set()
    for i, c in enumerate(raw["controls"] or []):
        where = f"{source_name} kontrola #{i + 1} ({c.get('id', '?')})"
        missing = [k for k in _REQUIRED if not c.get(k)]
        if missing:
            raise ProfileError(f"{where}: nedostaje {missing}")
        if c["id"] in seen:
            raise ProfileError(f"{where}: dupli ID")
        seen.add(c["id"])
        try:
            severity = Severity(c["severity"])
            verification = Verification(c["verification"])
        except ValueError as e:
            raise ProfileError(f"{where}: {e}") from e
        check = c.get("check")
        if verification is not Verification.ATTESTATION and not check:
            raise ProfileError(f"{where}: '{verification.value}' kontrola mora imati 'check'")
        classes = tuple(c.get("safety_classes", SAFETY_CLASSES))
        if not classes or any(k not in SAFETY_CLASSES for k in classes):
            raise ProfileError(f"{where}: safety_classes mora biti podskup {SAFETY_CLASSES}")
        controls.append(Control(
            id=c["id"], profile=pid, clause=str(c["clause"]), title=c["title"],
            description=c["description"].strip(), severity=severity, verification=verification,
            check=check, safety_classes=classes,
        ))
    if not controls:
        raise ProfileError(f"{source_name}: profil nema nijednu kontrolu")
    return Profile(id=pid, name=meta["name"], source=meta["source"], scope=meta["scope"].strip(),
                   controls=tuple(controls))
