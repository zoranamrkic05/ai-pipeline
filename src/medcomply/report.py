"""Izveštaj: tekst za terminal/CI, JSON kao paket dokaza i HTML sa traceability matricom."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone

from .engine import Report
from .evidence import MatrixRow, build_matrix
from .models import OK_STATUSES, Status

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
        "traceability": _matrix_dict(report),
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


# ---- traceability matrica ---------------------------------------------------------------------

def _matrix(report: Report) -> tuple[list[MatrixRow] | None, str | None]:
    """Matrica ili poruka zašto ne može da se napravi (greška se prikazuje, ne skriva)."""
    if "requirements" not in report.project.paths:
        return None, "Projekat nema katalog zahteva (paths.requirements)"
    try:
        return build_matrix(report.project), None
    except Exception as e:  # noqa: BLE001 – prikazuje se u izveštaju; odgovarajuće kontrole su ERROR
        return None, f"{type(e).__name__}: {e}"


def _matrix_dict(report: Report) -> dict:
    rows, error = _matrix(report)
    if rows is None:
        return {"error": error, "rows": []}
    return {"error": None, "rows": [
        {"requirement": r.requirement.id, "text": r.requirement.text, "code": r.code,
         "tests": r.tests, "risks": r.risks, "verified": r.verified} for r in rows]}


# ---- HTML -------------------------------------------------------------------------------------

_COLOR = {
    Status.PASS: "#1a7f37", Status.ATTESTED: "#1a7f37", Status.NOT_APPLICABLE: "#6e7781",
    Status.FAIL: "#cf222e", Status.ERROR: "#cf222e",
    Status.NEEDS_ATTESTATION: "#9a6700", Status.NOT_VERIFIED: "#9a6700",
}

_CSS = """
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;max-width:1200px;color:#1f2328;padding:0 1rem}
h1{margin-bottom:.2rem} .muted{color:#6e7781} table{border-collapse:collapse;width:100%;margin:1rem 0 2rem}
th,td{border-bottom:1px solid #d0d7de;padding:.4rem .5rem;text-align:left;vertical-align:top;font-size:.9rem}
th{background:#f6f8fa} .badge{display:inline-block;padding:.1rem .45rem;border-radius:1rem;color:#fff;font-size:.75rem;white-space:nowrap}
.cards{display:flex;gap:.75rem;flex-wrap:wrap;margin:1rem 0} .card{border:1px solid #d0d7de;border-radius:.5rem;padding:.6rem .9rem;min-width:8rem}
.card b{font-size:1.4rem;display:block} .block{background:#ffebe9;border:1px solid #cf222e;padding:.6rem 1rem;border-radius:.5rem}
ul{margin:.2rem 0;padding-left:1.1rem} code{font-size:.8rem;word-break:break-all}
"""


def _badge(status: Status) -> str:
    return f'<span class="badge" style="background:{_COLOR[status]}">{html.escape(_LABEL[status])}</span>'


def _ul(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>" if items else ""


def to_html(report: Report) -> str:
    e = html.escape
    p = report.project
    counts = report.counts()
    ok = sum(counts[s.value] for s in OK_STATUSES)
    out = [f"<!DOCTYPE html><html lang='sr'><head><meta charset='utf-8'><title>medcomply – {e(p.name)}</title>",
           f"<style>{_CSS}</style></head><body>",
           f"<h1>Izveštaj usklađenosti: {e(p.name)}</h1>",
           f"<p class='muted'>IEC 62304 klasa {e(p.safety_class)} · profili: "
           f"{e(', '.join(pr.id for pr in report.profiles))} · "
           f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</p>",
           "<p class='muted'>Izveštaj pokazuje spremnost za reviziju, ne sertifikaciju: šta je dokazano automatski, "
           "šta je potvrdio čovek i šta nedostaje.</p>"]
    if report.blocking:
        out.append(f"<p class='block'>⛔ Blokirano: {len(report.blocking)} kritičnih kontrola nije prošlo – "
                   + e(", ".join(r.control.id for r in report.blocking)) + "</p>")
    out.append("<div class='cards'>" + f"<div class='card'><b>{ok}/{len(report.results)}</b>u redu</div>"
               + "".join(f"<div class='card'><b>{v}</b>{_badge(Status(k))}</div>" for k, v in counts.items() if v)
               + "</div>")

    rows, error = _matrix(report)
    out.append("<h2>Traceability matrica</h2><p class='muted'>zahtev → kod → test → rezultat → rizik</p>")
    if rows is None:
        out.append(f"<p class='block'>Matrica nije napravljena: {e(error)}</p>")
    else:
        out.append("<table><tr><th>Zahtev</th><th>Kod</th><th>Testovi</th><th>Rizici</th><th>Status</th></tr>")
        for r in rows:
            tests = "".join(f"<li><code>{e(t.split('::')[-1])}</code> – {e(o)}</li>" for t, o in r.tests.items())
            code = "".join(f"<li><code>{e(c)}</code></li>" for c in r.code[:6])
            if len(r.code) > 6:
                code += f"<li class='muted'>… još {len(r.code) - 6}</li>"
            status = _badge(Status.PASS) if r.verified else _badge(Status.FAIL if r.tests else Status.NOT_VERIFIED)
            out.append(f"<tr><td><b>{e(r.requirement.id)}</b><br>{e(r.requirement.text)}</td>"
                       f"<td><ul>{code}</ul></td><td><ul>{tests}</ul></td>"
                       f"<td>{e(', '.join(r.risks))}</td><td>{status}</td></tr>")
        out.append("</table>")

    for profile in report.profiles:
        out.append(f"<h2>{e(profile.name)}</h2><p class='muted'>{e(profile.source)}</p>")
        out.append("<table><tr><th>Status</th><th>Kontrola</th><th>Član</th><th>Zahtev</th><th>Detalji</th></tr>")
        for r in (x for x in report.results if x.control.profile == profile.id):
            c = r.control
            details = list(r.details)
            if r.attestation:
                a = r.attestation
                details.append(f"Potvrdio: {a.by} ({a.role}), {a.date.isoformat()} – {a.statement}")
            flag = " ⛔" if r.blocking else ""
            out.append(f"<tr><td>{_badge(r.status)}{flag}</td><td><code>{e(c.id)}</code><br>"
                       f"<span class='muted'>{e(c.severity.value)} · {e(c.verification.value)}</span></td>"
                       f"<td>{e(c.clause)}</td><td>{e(c.title)}</td><td>{_ul(details)}</td></tr>")
        out.append("</table>")
    out.append("</body></html>")
    return "\n".join(out)
