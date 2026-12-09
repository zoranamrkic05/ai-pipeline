"""`medcomply review <projekat> --base origin/main`

1. uzme diff (base...HEAD) i checklist,
2. guard rail: dodati redovi sa tajnama ili ličnim podacima → diff se NE šalje (status "blocked"),
3. pošalje Claude-u i dobije nalaz u strogo zadatom JSON obliku,
4. upiše zapis (JSON) i komentar za PR (Markdown) u build/review/.

Bez ANTHROPIC_API_KEY zapis dobija status "skipped" (provera ai.review_recorded → NIJE PROVERENO).
Greška API-ja se ne guta: komanda pada i to se vidi u CI-ju.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from ..checks.privacy import find_personal_data
from ..checks.security import find_secrets
from ..evidence import git, parse_requirements
from ..project import Project

MODEL = "claude-opus-5-5"
MAX_DIFF_CHARS = 150_000
MAX_TOKENS = 16_000
RECORD_DIR = "build/review"

BASE_CHECKLIST = [
    "Da li se odsustvo podataka, greška ili neproveren ulaz ikad prikazuje kao bezbedan ili uspešan rezultat?",
    "Da li se neka greška (izuzetak, timeout, prazan odgovor) tiho preskače ili pretvara u prazan rezultat?",
    "Da li izmena unosi tajne (ključeve, lozinke) ili podatke o pacijentima u kod, testove ili logove?",
    "Da li nova ili izmenjena funkcionalnost ima ID zahteva u kodu i bar jedan test sa tim zahtevom?",
    "Da li je neki test oslabljen ili izmenjen samo da bi prošao, umesto da se ispravi kod?",
    "Da li konačna odluka sa posledicama po pacijenta ostaje na čoveku (ljudski nadzor)?",
    "Da li izmena šalje podatke spoljnom servisu koji nije na spisku odobrenih obrađivača?",
]

SYSTEM_PROMPT = """Ti si recenzent koda za medicinski softver koji podleže IEC 62304, ISO 14971 i GDPR.
Pregledaš pull request i tražiš probleme koji mogu da ugroze bezbednost pacijenta, tačnost rezultata,
traceability ili zaštitu podataka. Za svaki nalaz navedi stavku checklist-a (broj), fajl i red iz
diff-a, kratko objašnjenje rizika i predlog ispravke. Prijavljuj samo stvarne probleme vidljive u
diff-u; ako nema problema, vrati praznu listu nalaza. Ozbiljnost: "blocker" za ono što može da sakrije
opasnu interakciju, prikaže lažno bezbedan rezultat ili otkrije podatke pacijenta; "major" za kršenje
pravila projekta ili nedostatak traceability-ja; "minor" za ostalo. Piši na srpskom (latinica).
Tvoj nalaz je savet čoveku koji odobrava izmenu; ne odlučuješ o spajanju."""

FINDINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["blocker", "major", "minor"]},
                    "checklist_item": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    "file": {"type": "string"},
                    "line": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    "title": {"type": "string"},
                    "explanation": {"type": "string"},
                    "suggestion": {"type": "string"},
                    "requirement": {"type": "string"},
                },
                "required": ["severity", "checklist_item", "file", "line", "title", "explanation",
                             "suggestion", "requirement"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "findings"],
    "additionalProperties": False,
}


class ReviewError(RuntimeError):
    pass


# ---- ulaz ---------------------------------------------------------------------------------------

def project_checklist(project: Project) -> list[str]:
    """Stavke iz odeljka 'Checklist…' u katalogu zahteva projekta (numerisane ili sa crticom)."""
    if "requirements" not in project.paths or not project.path("requirements").exists():
        return []
    text = project.path("requirements").read_text(encoding="utf-8")
    m = re.search(r"^#+\s*Checklist.*$", text, re.IGNORECASE | re.MULTILINE)
    if not m:
        return []
    section = re.split(r"^#+\s", text[m.end():], maxsplit=1, flags=re.MULTILINE)[0]
    return [re.sub(r"^\s*(\d+\.|[-*])\s*", "", line).strip()
            for line in section.splitlines() if re.match(r"^\s*(\d+\.|[-*])\s+\S", line)]


def build_checklist(project: Project) -> list[str]:
    items = list(BASE_CHECKLIST)
    for item in project_checklist(project):
        if item not in items:
            items.append(item)
    return items


def get_diff(project: Project, base: str) -> str:
    return git(project, "diff", "--no-color", "--unified=3", f"{base}...HEAD")


def added_lines(diff: str) -> str:
    return "\n".join(line[1:] for line in diff.splitlines()
                     if line.startswith("+") and not line.startswith("+++"))


def guard_rail(project: Project, diff: str) -> list[str]:
    """Nalazi koji sprečavaju slanje diff-a spoljnom AI-u (GDPR čl. 44, HIPAA §164.502(e)).
    Vrednosti se ne ispisuju – samo vrsta nalaza."""
    added = added_lines(diff)
    allowed = set(((project.settings.get("privacy") or {}).get("allowed_email_domains")) or [])
    kinds = sorted({kind for _, kind in find_secrets(added)} | {kind for _, kind in find_personal_data(added, allowed)})
    return kinds


def build_prompt(project: Project, checklist: list[str], diff: str, truncated: bool) -> str:
    reqs, _ = parse_requirements(project) if "requirements" in project.paths else ({}, [])
    req_text = "\n".join(f"- {r.id}: {r.text} (prihvatanje: {r.acceptance})" for r in reqs.values())
    items = "\n".join(f"{i}. {c}" for i, c in enumerate(checklist, 1))
    note = "\n(Diff je skraćen zbog veličine; pregledaj ono što je priloženo.)" if truncated else ""
    return (f"Projekat: {project.name} (IEC 62304 klasa {project.safety_class})\n"
            f"Namena: {project.intended_use}\n\n"
            f"Katalog zahteva:\n{req_text or '(nema)'}\n\n"
            f"Checklist:\n{items}\n\n"
            f"Diff pull requesta:{note}\n```diff\n{diff}\n```")


# ---- poziv modela -------------------------------------------------------------------------------

def call_claude(prompt: str) -> tuple[dict, dict]:
    import anthropic

    client = anthropic.Anthropic()
    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": FINDINGS_SCHEMA}},
    ) as stream:
        message = stream.get_final_message()
    if message.stop_reason == "refusal":
        raise ReviewError("Model je odbio pregled (stop_reason=refusal)")
    if message.stop_reason == "max_tokens":
        raise ReviewError("Nalaz je prekinut (max_tokens) – povećaj MAX_TOKENS ili smanji diff")
    text = "".join(b.text for b in message.content if b.type == "text")
    try:
        result = json.loads(text)
    except json.JSONDecodeError as e:
        raise ReviewError(f"Model nije vratio ispravan JSON: {e}") from e
    meta = {"model": message.model, "stop_reason": message.stop_reason,
            "usage": {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens}}
    return result, meta


# ---- zapis --------------------------------------------------------------------------------------

def to_markdown(record: dict) -> str:
    lines = ["## 🤖 Claude review (medcomply)", ""]
    if record["status"] == "blocked":
        lines += ["⛔ **Diff nije poslat AI-u**: dodati redovi sadrže " + ", ".join(record["guard_rail"]) +
                  " (GDPR čl. 44, HIPAA §164.502(e)). Ukloni podatke pa ponovi.", ""]
    elif record["status"] == "skipped":
        lines += [f"Review nije pokrenut: {record['reason']}", ""]
    else:
        f = record["findings"]
        counts = {s: sum(1 for x in f if x["severity"] == s) for s in ("blocker", "major", "minor")}
        lines += [record["summary"], "",
                  f"Nalazi: **{counts['blocker']} blocker**, {counts['major']} major, {counts['minor']} minor", ""]
        checklist = record["checklist"]
        for x in f:
            item = x.get("checklist_item")
            ref = f" · checklist {item}: {checklist[item - 1]}" if isinstance(item, int) and 0 < item <= len(checklist) else ""
            loc = f"`{x['file']}`" + (f":{x['line']}" if x.get("line") else "")
            req = f" · {x['requirement']}" if x.get("requirement") else ""
            lines += [f"- **{x['severity']}** {loc} – {x['title']}{req}{ref}",
                      f"  {x['explanation']}", f"  *Predlog:* {x['suggestion']}"]
    lines += ["", f"<sub>Model {record.get('model', MODEL)} · base {record['base'][:7]} · head {record['head'][:7]} · "
                  "agent savetuje; spajanje odobrava čovek, a blokiraju deterministične provere.</sub>"]
    return "\n".join(lines)


def record_path(project: Project, out: Path | None = None) -> Path:
    rel = (project.settings.get("review") or {}).get("record", f"{RECORD_DIR}/review.json")
    return out or (project.root / rel)


def run_review(project: Project, base: str, out: Path | None = None) -> int:
    base_sha = git(project, "rev-parse", base).strip()
    head_sha = git(project, "rev-parse", "HEAD").strip()
    checklist = build_checklist(project)
    record = {"version": 1, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "requested_model": MODEL, "base": base_sha, "head": head_sha, "checklist": checklist,
              "advisory": True}
    diff = get_diff(project, base)
    record["diff_chars"] = len(diff)

    blocked = guard_rail(project, diff)
    if blocked:
        record.update(status="blocked", guard_rail=blocked, findings=[], summary="")
    elif not diff.strip():
        record.update(status="skipped", reason="nema izmena u odnosu na base", findings=[], summary="")
    elif not os.environ.get("ANTHROPIC_API_KEY"):
        record.update(status="skipped", reason="ANTHROPIC_API_KEY nije postavljen (npr. PR iz fork-a ili lokalno)",
                      findings=[], summary="")
    else:
        truncated = len(diff) > MAX_DIFF_CHARS
        result, meta = call_claude(build_prompt(project, checklist, diff[:MAX_DIFF_CHARS], truncated))
        record.update(status="completed", truncated=truncated, **meta, **result)

    path = record_path(project, out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    path.with_suffix(".md").write_text(to_markdown(record), encoding="utf-8")
    print(to_markdown(record))
    print(f"\nZapis: {path}")
    return 0
