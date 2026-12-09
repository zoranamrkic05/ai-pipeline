"""Kako se rezultat prikazuje lekaru (REQ-09).

Ekran ne sme da sugeriše „bezbedno“ kada podatak nedostaje. Zato ovde, a ne u JavaScript-u,
stoji jedina tabela status → ton i tekst: testovi je proveravaju, a ekran samo prikazuje
ono što API vrati. Ne postoji ton „safe“/„success“ i nijedna oznaka nije zelena.
"""
from __future__ import annotations

from .models import DrugMatch, MatchStatus, OverallStatus, PairStatus, PrescriptionReport, Severity

# Tonovi koje ekran sme da koristi (CSS klase tone-*). Namerno bez „safe“, „success“, „ok“.
TONES = ("danger", "warning", "caution", "unknown-level", "unverified", "no-record",
         "identified", "needs-confirmation", "neutral")
FORBIDDEN_TONES = {"safe", "success", "ok", "green", "bezbedno"}

_LEVEL_TONE = {
    Severity.MAJOR: "danger",
    Severity.MODERATE: "warning",
    Severity.MINOR: "caution",
    Severity.UNKNOWN: "unknown-level",
}


def _no_record_label(data_version: str) -> str:
    return (f"Nema zabeležene interakcije u verziji {data_version} baze – "
            "to nije potvrda da je kombinacija bez rizika")


# REQ-09: ukupan status recepta → ton i tekst
def overall_display(status: OverallStatus, data_version: str) -> dict:
    table = {
        OverallStatus.BLOCKED_MAJOR: (
            "danger", "Interakcija nivoa Major – recept se ne izdaje bez obrazloženja lekara"),
        OverallStatus.INTERACTIONS_FOUND: (
            "warning", "Pronađene interakcije – pregledajte svaki par"),
        OverallStatus.NOT_VERIFIED: (
            "unverified", "NIJE PROVERENO – za bar jedan lek nema podataka u bazi; "
                          "odsustvo podataka nije odsustvo interakcije"),
        OverallStatus.NO_INTERACTIONS_FOUND: ("no-record", _no_record_label(data_version)),
        OverallStatus.EMPTY: ("neutral", "Recept je prazan – dodajte lekove"),
    }
    tone, label = table[status]
    return {"tone": tone, "label": label, "verified": status not in (
        OverallStatus.NOT_VERIFIED, OverallStatus.EMPTY)}


# REQ-09: svaki par ima svoj ton; NOT_VERIFIED i „nema zapisa“ se razlikuju od potvrđene interakcije
def pair_display(status: PairStatus, level: Severity | None, message: str, data_version: str) -> dict:
    if status == PairStatus.INTERACTION:
        if level == Severity.UNKNOWN:
            label = "Interakcija postoji u bazi, nivo nepoznat (Unknown) – ne tretirati kao blagu"
        else:
            label = f"Interakcija nivoa {level.value} (doslovno iz baze)"
        return {"tone": _LEVEL_TONE[level], "label": label}
    if status == PairStatus.NO_INTERACTION_RECORDED:
        return {"tone": "no-record", "label": _no_record_label(data_version)}
    if status == PairStatus.NOT_VERIFIED:
        return {"tone": "unverified", "label": "NIJE PROVERENO – " + message}
    return {"tone": "warning", "label": message}  # DUPLICATE


# REQ-09, REQ-06: prepoznat naziv nije isto što i proveren recept
def match_display(match: DrugMatch) -> dict:
    if match.status == MatchStatus.CONFIRMED:
        return {"tone": "identified", "label": f"Prepoznat: {match.drug.name}"}
    if match.status == MatchStatus.NEEDS_CONFIRMATION:
        return {"tone": "needs-confirmation",
                "label": "Približan poklop – izaberite lek; do potvrde se ne proverava"}
    return {"tone": "unverified", "label": "Nije pronađen u bazi – neće biti proveren"}


def match_to_dict(match: DrugMatch) -> dict:
    def drug(d):
        return None if d is None else {"id": d.id, "name": d.name, "atc": d.atc}
    return {
        "query": match.query,
        "status": match.status.value,
        "drug": drug(match.drug),
        "candidates": [drug(c) for c in match.candidates],
        "score": match.score,
        "display": match_display(match),
    }


# REQ-09: izveštaj za ekran = izveštaj servisa + prikaz koji ne sugeriše „bezbedno“
def report_to_dict(report: PrescriptionReport) -> dict:
    out = report.to_dict()
    out["display"] = overall_display(report.status, report.data_version)
    out["matches"] = [match_to_dict(m) for m in report.matches]
    for pair_dict, pair in zip(out["pairs"], report.pairs):
        pair_dict["display"] = pair_display(pair.status, pair.level, pair.message, report.data_version)
    return out
