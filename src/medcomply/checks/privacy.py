"""Provere zaštite podataka o pacijentima (GDPR, HIPAA, ai-sdlc).

privacy.no_personal_data_in_repo       – GDPR čl. 9, 25, 32; HIPAA §164.514(b)(2)
privacy.no_personal_data_in_logs       – GDPR čl. 25(2)
privacy.no_personal_data_to_external_ai – GDPR čl. 28, 44–49; HIPAA §164.502(e) (guard rail)
privacy.external_services              – GDPR čl. 28 (spisak obrađivača; DPA potvrđuje čovek)

Podešavanja projekta su u compliance.yaml pod `settings.privacy` (vidi primer). Nalaz nikad ne
prikazuje sam lični podatak, samo fajl, red i vrstu – izveštaj je artefakt koji se deli.

`find_personal_data` / `assert_no_personal_data` su i runtime guard rail: AI review agent ih
poziva pre slanja diff-a spoljnom modelu.
"""
from __future__ import annotations

import ast
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import urlparse

from ..models import CheckOutcome
from ..registry import register
from ._files import (IGNORE_MARKER, LineIndex, list_project_files, location, privacy_settings,
                     python_files, read_text)

MAX_PER_FILE = 5  # toliko nalaza po fajlu se ispisuje; ostatak se samo broji


class PersonalDataError(ValueError):
    """Tekst sadrži podatke o ličnosti i ne sme da napusti sistem (npr. ka spoljnom AI-ju)."""


# ---- prepoznavanje ličnih podataka u tekstu ---------------------------------------------------

_JMBG = re.compile(r"(?<![\w.])(\d{13})(?![\w.])")
_LBO = re.compile(r"(?i)\b(?:lbo|zdravstven\w*[ \t]+knji\w*|broj[ \t]+osiguranj\w*)\b[^\d\n]{0,25}(\d{11})(?!\d)")
_EMAIL = re.compile(r"(?<![\w.+-])([A-Za-z0-9._%+-]+)@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})\b")
_PHONE = re.compile(
    r"(?<![\w.+])(?:(?:\+|00)381[\s\-/]?\(?0?\d{1,2}\)?[\s\-/]?\d{3}[\s\-/]?\d{3,4}"
    r"|06\d[\s\-/]?\d{3}[\s\-/]?\d{3,4})(?![\w.])")
_SSN = re.compile(r"(?<![\w-])(\d{3})-(\d{2})-(\d{4})(?![\w-])")

DEFAULT_ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "users.noreply.github.com"}
_RESERVED_TLDS = {"example", "test", "invalid", "localhost", "local"}
# Sistemske adrese koje ne pripadaju osobi (git remote, commit trailer „Co-Authored-By: … <noreply@…>“).
_NON_PERSONAL_LOCALS = {"git", "noreply", "no-reply", "no_reply", "donotreply", "do-not-reply"}
_FILE_TLDS = {"png", "jpg", "jpeg", "gif", "svg", "webp", "py", "js", "ts", "css", "html", "md"}


def valid_jmbg(digits: str) -> bool:
    """JMBG: DDMMGGGRRBBBK, kontrolna cifra po modulu 11 i ispravan datum rođenja."""
    if len(digits) != 13 or not digits.isdigit():
        return False
    d = [int(c) for c in digits]
    m = 11 - (7 * (d[0] + d[6]) + 6 * (d[1] + d[7]) + 5 * (d[2] + d[8])
              + 4 * (d[3] + d[9]) + 3 * (d[4] + d[10]) + 2 * (d[5] + d[11])) % 11
    if m > 9:
        m = 0
    if m != d[12]:
        return False
    day, month, yyy = int(digits[0:2]), int(digits[2:4]), int(digits[4:7])
    year = 1000 + yyy if yyy >= 800 else 2000 + yyy
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _valid_ssn(area: str, group: str, serial: str) -> bool:
    return area not in ("000", "666") and not area.startswith("9") and group != "00" and serial != "0000"


def find_personal_data(text: str, allowed_email_domains: set[str] | None = None) -> list[tuple[int, str]]:
    """(broj reda, vrsta podatka) za svaki pronađeni lični podatak. Vrednost se ne vraća."""
    allowed = DEFAULT_ALLOWED_EMAIL_DOMAINS | {d.lower() for d in (allowed_email_domains or ())}
    idx = LineIndex(text)
    found: set[tuple[int, str]] = set()

    def add(m: re.Match, kind: str) -> None:
        no = idx.line_no(m.start())
        if not idx.ignored(no):
            found.add((no, kind))

    for m in _JMBG.finditer(text):
        if valid_jmbg(m.group(1)):
            add(m, "JMBG")
    lower = text.lower()
    has_lbo_context = any(k in lower for k in ("lbo", "zdravstven", "osiguranj"))
    for m in (_LBO.finditer(text) if has_lbo_context else ()):
        add(m, "LBO / broj zdravstvenog osiguranja")
    for m in (_EMAIL.finditer(text) if "@" in text else ()):
        local, domain = m.group(1).lower(), m.group(2).lower()
        tld = domain.rsplit(".", 1)[-1]
        if not (domain in allowed or tld in _RESERVED_TLDS or tld in _FILE_TLDS
                or local in _NON_PERSONAL_LOCALS or any(domain.endswith("." + a) for a in allowed)):
            add(m, "e-mail adresa")
    for m in (_PHONE.finditer(text) if ("381" in text or "06" in text) else ()):
        add(m, "broj telefona")
    for m in _SSN.finditer(text):
        if _valid_ssn(*m.groups()):
            add(m, "SSN (HIPAA identifikator)")
    return sorted(found)


def assert_no_personal_data(text: str, what: str = "tekst") -> None:
    """Guard rail: baca PersonalDataError ako tekst sadrži lične podatke (bez prikaza vrednosti)."""
    found = find_personal_data(text)
    if found:
        summary = ", ".join(f"red {no}: {kind}" for no, kind in found[:MAX_PER_FILE])
        raise PersonalDataError(f"{what} sadrži podatke o ličnosti ({summary}); slanje je blokirano "
                                "(GDPR čl. 44, HIPAA §164.502(e))")


# ---- kolone tabela sa ličnim podacima ---------------------------------------------------------

PII_COLUMNS = {
    "jmbg", "lbo", "prezime", "imeiprezime", "imeprezime", "imepacijenta", "pacijent", "adresa",
    "telefon", "brojtelefona", "mobilni", "email", "emailadresa", "datumrodjenja",
    "brojkartona", "brojzdravstveneknjizice", "zdravstvenaknjizica",
    "ssn", "firstname", "lastname", "fullname", "patientname", "patient", "dateofbirth", "dob",
    "birthdate", "address", "phone", "phonenumber", "mrn", "medicalrecordnumber", "insuranceid",
}


def _normalize(s: str) -> str:
    s = s.lower().replace("đ", "dj")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s)


def pii_columns(text: str) -> list[str]:
    """Kolone iz zaglavlja CSV/TSV fajla koje nose identifikatore osoba."""
    header = next((ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")), "")
    delim = max(",;\t|", key=header.count)
    return [c.strip().strip('"') for c in header.split(delim) if _normalize(c) in PII_COLUMNS]


@register("privacy.no_personal_data_in_repo")
def no_personal_data_in_repo(project) -> CheckOutcome:
    settings = privacy_settings(project)
    allowed = set(settings.get("allowed_email_domains") or [])
    files = list_project_files(project)
    findings: list[str] = []
    ignored = 0
    for rel in files.files:
        text = read_text(files.root / rel)
        if text is None:
            continue
        ignored += sum(1 for ln in text.splitlines() if IGNORE_MARKER in ln)
        if rel.lower().endswith((".csv", ".tsv")):
            cols = pii_columns(text)
            if cols:
                findings.append(f"{rel}: tabela sa kolonama ličnih podataka ({', '.join(cols)})")
        hits = find_personal_data(text, allowed)
        for no, kind in hits[:MAX_PER_FILE]:
            findings.append(f"{location(rel, no)}: {kind}")
        if len(hits) > MAX_PER_FILE:
            findings.append(f"{rel}: još {len(hits) - MAX_PER_FILE} nalaza")

    details = [f"Pregledano {len(files.files)} fajlova (izvor: {files.source})",
               "Traži se: JMBG (sa kontrolnom cifrom), LBO, e-mail, telefon, SSN, kolone tabela sa identifikatorima"]
    if ignored:
        details.append(f"Redova izuzetih oznakom '{IGNORE_MARKER}': {ignored}")
    if findings:
        return CheckOutcome(False, findings + details + [
            "Ukloni podatke iz repoa (i iz istorije), test podatke zameni izmišljenim ili anonimizovanim."])
    return CheckOutcome(True, details + ["Nisu nađeni podaci o pacijentima"],
                        [f"{files.root.name}: {len(files.files)} fajlova"])


# ---- statička analiza Python koda --------------------------------------------------------------

PII_TOKENS = {"patient", "patients", "pacijent", "pacijenta", "pacijenti", "pacijentu", "jmbg", "lbo",
              "ssn", "prezime", "surname", "lastname", "firstname", "fullname", "email", "phone",
              "telefon", "address", "adresa", "dob", "birth", "birthdate", "rodjenja", "diagnosis",
              "dijagnoza", "mrn"}
PII_IDENTIFIERS = {"first_name", "last_name", "full_name", "ime_prezime", "date_of_birth", "datum_rodjenja"}

DEFAULT_SANITIZERS = {"anonymize", "anonymise", "deidentify", "de_identify", "pseudonymize", "redact", "mask"}

# modul → (naziv servisa, da li je AI servis); prepoznaje se i podmodul (npr. google.genai.types)
EXTERNAL_MODULES: dict[str, tuple[str, bool]] = {
    "anthropic": ("Anthropic API", True),
    "openai": ("OpenAI API", True),
    "google.generativeai": ("Google Gemini API", True),
    "google.genai": ("Google Gemini API", True),
    "vertexai": ("Google Vertex AI", True),
    "cohere": ("Cohere API", True),
    "mistralai": ("Mistral API", True),
    "groq": ("Groq API", True),
    "replicate": ("Replicate API", True),
    "huggingface_hub": ("Hugging Face API", True),
    "boto3": ("AWS", False),
    "sentry_sdk": ("Sentry", False),
    "twilio": ("Twilio", False),
    "sendgrid": ("SendGrid", False),
    "smtplib": ("SMTP e-mail server", False),
    # generički klijenti: servis je host iz URL-a
    "requests": ("HTTP", False),
    "httpx": ("HTTP", False),
    "aiohttp": ("HTTP", False),
    "urllib3": ("HTTP", False),
    "urllib.request": ("HTTP", False),
    "http.client": ("HTTP", False),
}
GENERIC_HTTP = "HTTP"
AI_SEND_METHODS = {"create", "stream", "generate_content", "send_message", "invoke", "invoke_model",
                   "complete", "chat", "predict", "run"}
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log"}
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


def _tokens(identifier: str) -> list[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", identifier)
    return [t for t in _normalize_ident(s).split("_") if t]


def _normalize_ident(s: str) -> str:
    s = s.lower().replace("đ", "dj")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def is_pii_identifier(name: str) -> bool:
    n = _normalize_ident(name)
    return n in PII_IDENTIFIERS or any(t in PII_TOKENS for t in _tokens(name))


def _dotted(node: ast.AST) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    if isinstance(node, ast.Call):
        inner = _dotted(node.func)
        return ".".join([inner or "?"] + list(reversed(parts))) if inner else None
    return None


def _pii_in(nodes, sanitizers: set[str]) -> list[str]:
    """Identifikatori ličnih podataka u argumentima poziva (podstabla sanitizera se preskaču)."""
    found: list[str] = []
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Call):
            name = _dotted(node.func) or ""
            if name.split(".")[-1] in sanitizers:
                continue
        if isinstance(node, ast.Name) and is_pii_identifier(node.id):
            found.append(node.id)
        elif isinstance(node, ast.Attribute) and is_pii_identifier(node.attr):
            found.append(node.attr)
        elif isinstance(node, ast.keyword) and node.arg and is_pii_identifier(node.arg):
            found.append(node.arg)
        elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
              and re.fullmatch(r"[A-Za-z_]\w*", node.value) and is_pii_identifier(node.value)):
            found.append(node.value)  # row["jmbg"], {"email": ...}
        if isinstance(node, ast.keyword):
            stack.append(node.value)
        else:
            stack.extend(ast.iter_child_nodes(node))
    return sorted(set(found))


def _external_module(module: str) -> tuple[str, str, bool] | None:
    for key, (service, ai) in EXTERNAL_MODULES.items():
        if module == key or module.startswith(key + "."):
            return key, service, ai
    return None


@dataclass
class _PyFile:
    rel: str
    tree: ast.Module
    aliases: dict[str, tuple[str, str, bool]]  # lokalno ime → (modul, servis, AI)


def _parse_python(project) -> tuple[list[_PyFile], list[str]]:
    files = list_project_files(project)
    parsed, notes = [], []
    for rel in python_files(project, files):
        text = read_text(files.root / rel)
        if text is None:
            continue
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as e:
            raise SyntaxError(f"{rel}: kod ne može da se analizira ({e.msg}, red {e.lineno})") from e
        aliases: dict[str, tuple[str, str, bool]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    ext = _external_module(a.name)
                    if ext:
                        aliases[(a.asname or a.name).split(".")[0]] = ext
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for a in node.names:
                    ext = _external_module(f"{node.module}.{a.name}") or _external_module(node.module)
                    if ext:
                        aliases[a.asname or a.name] = ext
        parsed.append(_PyFile(rel, tree, aliases))
    notes.append(f"Analizirano {len(parsed)} Python fajlova van testova (izvor: {files.source})")
    return parsed, notes


def _sanitizers(project) -> set[str]:
    return DEFAULT_SANITIZERS | set(privacy_settings(project).get("sanitizers") or [])


@register("privacy.no_personal_data_in_logs")
def no_personal_data_in_logs(project) -> CheckOutcome:
    sanitizers = _sanitizers(project)
    findings: list[str] = []
    files = list_project_files(project)
    for rel in files.files:
        p = PurePosixPath(rel)
        if p.suffix == ".log" or "logs" in p.parts[:-1]:
            findings.append(f"{rel}: log fajl je u repou")

    parsed, details = _parse_python(project)
    sites = 0
    for f in parsed:
        for node in ast.walk(f.tree):
            target, args = None, []
            if isinstance(node, ast.Call):
                name = _dotted(node.func) or ""
                parts = name.split(".")
                if name == "print" or (parts[-1] in LOG_METHODS and len(parts) > 1
                                       and any("log" in x.lower() for x in parts[:-1])):
                    target, args = name, node.args + node.keywords
            elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                target, args = f"raise {_dotted(node.exc.func) or '?'}", node.exc.args + node.exc.keywords
            if target is None:
                continue
            sites += 1
            pii = _pii_in(args, sanitizers)
            if pii:
                findings.append(f"{location(f.rel, node.lineno)}: {target}(…) beleži {', '.join(pii)}")
    details.append(f"Pregledano mesta logovanja/poruka o greškama: {sites}")
    if findings:
        return CheckOutcome(False, findings + details + [
            "Loguj ID zapisa ili anonimizovanu vrednost (npr. kroz sanitizer), ne lične podatke."])
    return CheckOutcome(True, details + ["Logovi i poruke o greškama ne beleže lične podatke"])


def _external_calls(project):
    """(fajl, red, poziv, servis, AI?, lični podaci u argumentima) za svaki poziv spoljnog servisa."""
    sanitizers = _sanitizers(project)
    parsed, notes = _parse_python(project)
    calls = []
    for f in parsed:
        if not f.aliases:
            continue
        uses_ai = any(ai for _, _, ai in f.aliases.values())
        for node in ast.walk(f.tree):
            if not isinstance(node, ast.Call):
                continue
            name = _dotted(node.func) or ""
            parts = name.split(".")
            ext = f.aliases.get(parts[0])
            if ext is None and uses_ai and len(parts) > 1 and parts[-1] in AI_SEND_METHODS:
                ext = next(v for v in f.aliases.values() if v[2])
            if ext is None:
                continue
            pii = _pii_in(node.args + node.keywords, sanitizers)
            calls.append((f.rel, node.lineno, name, ext[1], ext[2], pii))
    return calls, notes, parsed


@register("privacy.no_personal_data_to_external_ai")
def no_personal_data_to_external_ai(project) -> CheckOutcome:
    calls, details, _ = _external_calls(project)
    findings = [f"{location(rel, line)}: {name}(…) šalje {', '.join(pii)} → {service}"
                for rel, line, name, service, _ai, pii in calls if pii]
    ai_calls = sum(1 for c in calls if c[4])
    details.append(f"Poziva spoljnih servisa: {len(calls)} (od toga AI: {ai_calls})")
    details.append("Podatke u repou (do kojih AI asistent u razvoju dolazi) pokriva GDPR-9-NO-PATIENT-DATA-IN-REPO")
    if findings:
        return CheckOutcome(False, findings + details + [
            "Podaci pacijenata ne smeju spoljnom AI/servisu van EU bez osnova za prenos (GDPR čl. 44–49) "
            "i BAA (HIPAA); prosledi samo anonimizovane podatke kroz sanitizer."])
    return CheckOutcome(True, details + ["Nijedan poziv spoljnog servisa ne prosleđuje lične podatke"])


# ---- spisak spoljnih servisa (GDPR čl. 28) -----------------------------------------------------

def _hosts(tree: ast.Module) -> set[str]:
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                  and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    hosts = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            for url in re.findall(r"https?://[^\s\"'<>]+", node.value):
                host = (urlparse(url).hostname or "").lower()
                tld = host.rsplit(".", 1)[-1]
                if host and host not in _LOCAL_HOSTS and tld not in _RESERVED_TLDS \
                        and not re.fullmatch(r"example\.(com|org|net)", host):
                    hosts.add(host)
    return hosts


def _declared_services(project) -> list[dict]:
    raw = privacy_settings(project).get("external_services") or []
    for i, s in enumerate(raw):
        if not isinstance(s, dict) or not s.get("name") or not s.get("match") or not s.get("location"):
            raise ValueError(f"settings.privacy.external_services #{i + 1}: obavezni su name, match i location")
    return raw


def _matches(entry: dict, item: str) -> bool:
    for m in entry["match"]:
        m = str(m).lower()
        if item == m or item.endswith("." + m) or item.startswith(m + "."):
            return True
    return False


@register("privacy.external_services")
def external_services(project) -> CheckOutcome:
    declared = _declared_services(project)
    calls, details, parsed = _external_calls(project)

    used: dict[str, set[str]] = {}  # stavka (modul ili host) → fajlovi
    for f in parsed:
        for module, service, _ai in f.aliases.values():
            if service != GENERIC_HTTP:
                used.setdefault(module, set()).add(f.rel)
        for host in _hosts(f.tree):
            used.setdefault(host, set()).add(f.rel)

    undeclared, evidence = [], []
    for item, where in sorted(used.items()):
        entry = next((e for e in declared if _matches(e, item)), None)
        if entry is None:
            undeclared.append(f"{item} (u {', '.join(sorted(where))}) nije na spisku obrađivača")
            continue
        line = f"{entry['name']} [{entry['location']}]: {item}"
        if entry.get("personal_data"):
            line += " – prima lične podatke: potrebni DPA (čl. 28) i osnov za prenos van EU (čl. 44–49)"
        evidence.append(line)

    unused = [e["name"] for e in declared if not any(_matches(e, i) for i in used)]
    if unused:
        details.append(f"Deklarisano, a nije nađeno u kodu: {', '.join(unused)}")
    if undeclared:
        return CheckOutcome(False, undeclared + details + [
            "Dodaj servis u settings.privacy.external_services u compliance.yaml (naziv, lokacija, lični podaci)."])
    if not used:
        return CheckOutcome(True, details + ["Kod ne poziva spoljne servise"], [])
    return CheckOutcome(True, details + [f"Spoljni servisi: {len(evidence)}, svi deklarisani"] + evidence, evidence)
