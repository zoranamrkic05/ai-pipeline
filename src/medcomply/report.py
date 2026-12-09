"""Izveštaj: tekst za terminal/CI i JSON kao paket dokaza (osnova za HTML izveštaj)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .engine import Report
from .models import Status

_LABEL = {
    Status.PASS: "PROŠLO",
    Status.FAIL: "PALO",
    Status.ERROR: "GREŠKA",
    Status.ATTESTED: "POTVRĐENO",
    Status.NEEDS_ATTESTATION: "POTREBNA POTVRDA",
    Status.NOT_VERIFIED: "NIJE PROVERENO",
    Status.NOT_APPLICABLE: "NE VAŽI",
}


def to_text(report: Report) -> str:
    p = report.project
    lines = [
        f"Projekat: {p.name}  (IEC 62304 klasa {p.safety_class})",
        f"Profili: {', '.join(pr.id for pr in report.profiles)}",
        "",
    ]
    for profile in report.profiles:
        lines.append(f"== {profile.name}")
        for r in (x for x in report.results if x.control.profile == profile.id):
            c = r.control
            flag = "  ⛔" if r.blocking else ""
            lines.append(f"  [{_LABEL[r.status]:<16}] {c.id:<28} {c.clause:<14} {c.title}{flag}")
            for d in r.details:
                lines.append(f"      - {d}")
            if r.attestation:
                a = r.attestation
                lines.append(f"      - potvrdio: {a.by} ({a.role}), {a.date.isoformat()}")
        lines.append("")
    counts = report.counts()
    lines.append("Ukupno: " + ", ".join(f"{_LABEL[Status(k)]} {v}" for k, v in counts.items() if v))
    if report.blocking:
        lines.append(f"⛔ Blokirano: {len(report.blocking)} kritičnih kontrola nije prošlo.")
    lines.append("Napomena: izveštaj pokazuje spremnost za reviziju, ne sertifikaciju.")
    return "\n".join(lines)


def to_dict(report: Report) -> dict:
    p = report.project
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "project": {"name": p.name, "safety_class": p.safety_class, "intended_use": p.intended_use},
        "profiles": [{"id": pr.id, "name": pr.name, "source": pr.source} for pr in report.profiles],
        "summary": report.counts(),
        "blocking": [r.control.id for r in report.blocking],
        "controls": [
            {
                "id": r.control.id,
                "profile": r.control.profile,
                "clause": r.control.clause,
                "title": r.control.title,
                "severity": r.control.severity.value,
                "verification": r.control.verification.value,
                "check": r.control.check,
                "status": r.status.value,
                "details": r.details,
                "evidence": r.evidence,
                "attestation": None if not r.attestation else {
                    "by": r.attestation.by, "role": r.attestation.role,
                    "date": r.attestation.date.isoformat(), "statement": r.attestation.statement,
                },
            }
            for r in report.results
        ],
    }


def to_json(report: Report) -> str:
    return json.dumps(to_dict(report), ensure_ascii=False, indent=2)
