"""Domenski modeli. Namerno nema statusa 'SAFE' – sistem može reći samo
'nema zabeležene interakcije u verziji X baze' ili 'nije provereno'."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    MAJOR = "Major"
    MODERATE = "Moderate"
    MINOR = "Minor"
    UNKNOWN = "Unknown"  # interakcija postoji u bazi, ali nivo nije poznat


# Unknown je rangiran iznad Minor: nepoznat nivo ne sme da se tretira kao blag.
SEVERITY_RANK = {Severity.MINOR: 1, Severity.UNKNOWN: 2, Severity.MODERATE: 3, Severity.MAJOR: 4}


class PairStatus(str, Enum):
    INTERACTION = "INTERACTION"                    # par postoji u bazi
    NO_INTERACTION_RECORDED = "NO_INTERACTION_RECORDED"  # oba leka poznata, par nije u bazi
    NOT_VERIFIED = "NOT_VERIFIED"                  # bar jedan lek nije potvrđen u bazi (REQ-04)
    DUPLICATE = "DUPLICATE"                        # isti lek upisan dva puta


class MatchStatus(str, Enum):
    CONFIRMED = "CONFIRMED"                    # tačan naziv ili sinonim
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"  # približan poklop – lekar mora da potvrdi (REQ-06)
    NOT_FOUND = "NOT_FOUND"


class OverallStatus(str, Enum):
    BLOCKED_MAJOR = "BLOCKED_MAJOR"            # ima Major par – traži obrazloženje (REQ-03)
    INTERACTIONS_FOUND = "INTERACTIONS_FOUND"
    NOT_VERIFIED = "NOT_VERIFIED"              # nešto nije provereno – nikad "bezbedno" (REQ-04)
    NO_INTERACTIONS_FOUND = "NO_INTERACTIONS_FOUND"
    EMPTY = "EMPTY"


@dataclass(frozen=True)
class Drug:
    id: str
    name: str
    atc: str | None = None


@dataclass
class DrugMatch:
    query: str
    status: MatchStatus
    drug: Drug | None = None
    candidates: list[Drug] = field(default_factory=list)
    score: float = 0.0


@dataclass(frozen=True)
class Interaction:
    drug_a: str
    drug_b: str
    level: Severity
    mechanism: str | None = None
    management: str | None = None


@dataclass
class PairResult:
    query_a: str
    query_b: str
    status: PairStatus
    drug_a: Drug | None = None
    drug_b: Drug | None = None
    level: Severity | None = None
    mechanism: str | None = None
    management: str | None = None
    message: str = ""


@dataclass(frozen=True)
class FoodInteraction:
    drug_id: str
    food: str
    level: str | None
    description: str | None
    management: str | None
    source: str | None


@dataclass
class PrescriptionReport:
    status: OverallStatus
    matches: list[DrugMatch]
    pairs: list[PairResult]
    food: dict[str, list[FoodInteraction]]
    data_version: str
    requires_justification: bool
    unverified_drugs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        def conv(o):
            if isinstance(o, Enum):
                return o.value
            if isinstance(o, dict):
                return {k: conv(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [conv(v) for v in o]
            return o
        return conv(asdict(self))
