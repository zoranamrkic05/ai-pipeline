"""Osnovni tipovi frameworka: kontrola iz regulative, rezultat provere, potvrda čoveka."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum


class Severity(str, Enum):
    CRITICAL = "critical"  # pad blokira merge
    MAJOR = "major"        # pad blokira release
    MINOR = "minor"        # pad se prijavljuje


class Verification(str, Enum):
    AUTOMATED = "automated"      # mašina proverava u potpunosti
    EVIDENCE = "evidence"        # mašina proverava da artefakt postoji, sadržaj potvrđuje čovek
    ATTESTATION = "attestation"  # samo potvrda čoveka (organizaciona/pravna obaveza)


class Status(str, Enum):
    PASS = "PASS"                            # automatska provera je prošla
    FAIL = "FAIL"                            # provera je pala
    ERROR = "ERROR"                          # provera nije mogla da se izvrši – nikad prolaz
    ATTESTED = "ATTESTED"                    # čovek je potvrdio (ko, kada, šta)
    NEEDS_ATTESTATION = "NEEDS_ATTESTATION"  # čeka potvrdu čoveka
    NOT_VERIFIED = "NOT_VERIFIED"            # provera nije implementirana ili nije pokrenuta
    NOT_APPLICABLE = "NOT_APPLICABLE"        # ne važi za klasu bezbednosti ovog projekta


# Jedini statusi koji se smeju prikazati kao "u redu". Sve ostalo je otvoreno pitanje.
OK_STATUSES = frozenset({Status.PASS, Status.ATTESTED, Status.NOT_APPLICABLE})

SAFETY_CLASSES = ("A", "B", "C")  # IEC 62304 4.3


@dataclass(frozen=True)
class Control:
    id: str
    profile: str
    clause: str
    title: str
    description: str
    severity: Severity
    verification: Verification
    check: str | None = None  # ID implementacije provere (za automated/evidence)
    safety_classes: tuple[str, ...] = SAFETY_CLASSES


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    source: str
    scope: str
    controls: tuple[Control, ...]


@dataclass(frozen=True)
class Attestation:
    control: str
    by: str
    role: str
    date: date
    statement: str


class NotVerified(Exception):
    """Provera ne može da donese sud u ovom kontekstu (npr. mapiranje nije podešeno, ili odobrenja
    se vide samo u CI-ju). Engine daje NOT_VERIFIED sa ovom porukom – nikad PASS, nikad tiho."""


@dataclass
class CheckOutcome:
    """Ono što vraća implementacija provere."""
    passed: bool
    details: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)  # artefakti koji dokazuju rezultat


@dataclass
class ControlResult:
    control: Control
    status: Status
    details: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    attestation: Attestation | None = None

    @property
    def blocking(self) -> bool:
        """Pala ili neizvršena kritična kontrola blokira merge."""
        return self.status in (Status.FAIL, Status.ERROR) and self.control.severity is Severity.CRITICAL
