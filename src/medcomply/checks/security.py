"""Provere tajni u repou i sadržaja .gitignore.

security.no_secrets  – GDPR čl. 5(1)(f), 32; HIPAA §164.312(a)(1), (d)
security.gitignore   – GDPR čl. 25, 32

Nalaz nikad ne prikazuje samu tajnu (izveštaj je artefakt koji se deli): samo fajl, red i vrstu.
"""
from __future__ import annotations

import bisect
import fnmatch
import re
import subprocess
from pathlib import Path, PurePosixPath

from ..models import CheckOutcome
from ..registry import register
from ._files import IGNORE_MARKER, LineIndex, list_project_files, location, privacy_settings, read_text

# ---- tajne ----------------------------------------------------------------------------------

# Obrasci visoke pouzdanosti (format ključa je jedinstven) – koriste se i za istoriju commita.
TOKEN_PATTERNS: list[tuple[str, tuple[str, ...], re.Pattern]] = [
    # (vrsta, brzi filter: bar jedan podstring mora postojati u tekstu, regex)
    ("privatni ključ", ("PRIVATE KEY",),
     re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----")),
    ("Anthropic API ključ", ("sk-ant-",), re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI API ključ", ("sk-",),
     re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{20,}T3BlbkFJ[A-Za-z0-9]{20,}|\bsk-proj-[A-Za-z0-9_\-]{40,}")),
    ("AWS pristupni ključ", ("AKIA", "ASIA"), re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_"),
     re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{60,}")),
    ("Slack token", ("xox",), re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API ključ", ("AIza",), re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Stripe live ključ", ("_live_",), re.compile(r"\b[rs]k_live_[0-9A-Za-z]{20,}")),
]
_ASSIGN_KEYWORDS = ("password", "passwd", "pwd", "lozinka", "secret", "api_key", "api-key", "apikey",
                    "token", "private_key", "private-key", "privatekey")

# Obrasci koji zavise od konteksta (dodela lozinke, connection string sa lozinkom).
_ASSIGN = re.compile(
    r"(?i)\b(password|passwd|pwd|lozinka|secret|api[_-]?key|access[_-]?token|auth[_-]?token|"
    r"client[_-]?secret|private[_-]?key)\b[\"']?\s*[:=]\s*[\"']([^\"'\s]{8,})[\"']")
_CONN = re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s:/@\"']+:([^\s@\"'/]{3,})@[^\s\"']+")
_PLACEHOLDER = re.compile(r"(?i)^(<.*>|\$?\{.*\}|x+|\*+|\.+|changeme|change_me|password|lozinka|"
                          r"secret|your[_-].*|dummy.*|example.*|placeholder|todo|none|null|test.*|fake.*)$")

# Fajlovi koji po imenu nose tajne i ne smeju u repo bez obzira na sadržaj.
SECRET_FILE_GLOBS = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa", "id_dsa",
                     "id_ecdsa", "id_ed25519", "credentials*.json", "*.keystore", "*.jks"]
SECRET_FILE_ALLOWED = [".env.example", ".env.sample", ".env.template"]


def find_secrets(text: str) -> list[tuple[int, str]]:
    """(broj reda, vrsta tajne) za svaki red koji sadrži tajnu. Koristi se i u pre-commit hook-u."""
    idx = LineIndex(text)
    found: dict[int, str] = {}  # najviše jedan nalaz po redu (prvi, najpouzdaniji)

    def add(m: re.Match, kind: str) -> None:
        no = idx.line_no(m.start())
        if no not in found and not idx.ignored(no):
            found[no] = kind

    for kind, rx in _active_tokens(text):
        for m in rx.finditer(text):
            add(m, kind)
    lower = text.lower()
    if any(k in lower for k in _ASSIGN_KEYWORDS):
        for m in _ASSIGN.finditer(text):
            if not _PLACEHOLDER.match(m.group(2)) and not _looks_like_reference(m.group(2)):
                add(m, f"vrednost za '{m.group(1)}' u kodu")
    for m in (_CONN.finditer(text) if "://" in text else ()):
        if not _PLACEHOLDER.match(m.group(1)) and not _looks_like_reference(m.group(1)):
            add(m, "connection string sa lozinkom")
    return sorted(found.items())


def _active_tokens(text: str):
    """Obrasci čiji se podstring pojavljuje u tekstu (regex nad velikim fajlovima je skup)."""
    return [(kind, rx) for kind, needles, rx in TOKEN_PATTERNS if any(n in text for n in needles)]


def _looks_like_reference(value: str) -> bool:
    """os.environ[...], ${VAR}, %VAR% – referenca na tajnu, ne tajna."""
    return value.startswith(("$", "%", "os.environ", "env:")) or "environ" in value


def is_secret_file(rel: str) -> bool:
    name = PurePosixPath(rel).name
    if name in SECRET_FILE_ALLOWED:
        return False
    return any(fnmatch.fnmatchcase(name, g) for g in SECRET_FILE_GLOBS)


def count_ignored_lines(text: str) -> int:
    return sum(1 for line in text.splitlines() if IGNORE_MARKER in line)


@register("security.no_secrets")
def no_secrets(project) -> CheckOutcome:
    files = list_project_files(project)
    findings: list[str] = []
    ignored = 0
    for rel in files.files:
        if is_secret_file(rel):
            findings.append(f"{rel}: fajl sa tajnama ne sme u repo (dodaj ga u .gitignore)")
            continue
        text = read_text(files.root / rel)
        if text is None:
            continue
        ignored += count_ignored_lines(text)
        findings += [f"{location(rel, no)}: {kind}" for no, kind in find_secrets(text)]

    details = [f"Pregledano {len(files.files)} fajlova (izvor: {files.source})"]
    if ignored:
        details.append(f"Redova izuzetih oznakom '{IGNORE_MARKER}': {ignored}")

    if privacy_settings(project).get("scan_history", True):
        hist = _history_secrets(files.root)
        if hist is None:
            details.append("Istorija commita nije pregledana (projekat nije u git repou)")
        else:
            details.append("Pregledana istorija commita (obrasci ključeva visoke pouzdanosti)")
            findings += hist

    if findings:
        return CheckOutcome(False, findings + details + [
            "Tajnu ukloni iz koda, premesti u promenljivu okruženja i smatraj je kompromitovanom (rotiraj je)."])
    return CheckOutcome(True, details + ["Nisu nađene tajne"], [f"{files.root.name}: {len(files.files)} fajlova"])


def _history_secrets(root: Path) -> list[str] | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "log", "-p", "--all", "--no-color", "--format=commit %h", "--", "."],
            capture_output=True, check=True, timeout=300,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    # Regex preko celog izlaza; commit i fajl nalaza se nalaze po poziciji poslednjeg zaglavlja.
    idx = LineIndex(out)
    commits = [(m.start(), m.group(1)) for m in re.finditer(r"^commit (\w+)$", out, re.M)]
    paths = [(m.start(), m.group(1)) for m in re.finditer(r"^\+\+\+ (?:b/)?(.*)$", out, re.M)]

    def last_before(headers, pos):
        i = bisect.bisect_right([h[0] for h in headers], pos) - 1
        return headers[i][1] if i >= 0 else "?"

    findings, seen = [], set()
    for kind, rx in _active_tokens(out):
        for m in rx.finditer(out):
            line = idx.line(idx.line_no(m.start()))
            if not line.startswith("+") or line.startswith("+++") or IGNORE_MARKER in line:
                continue
            commit, path = last_before(commits, m.start()), last_before(paths, m.start())
            if (path, kind) not in seen:
                seen.add((path, kind))
                findings.append(f"istorija: commit {commit}, {path}: {kind}")
    return findings


# ---- .gitignore -----------------------------------------------------------------------------

# Obavezni unosi (GDPR čl. 25, 32) → primeri putanja koje moraju biti ignorisane.
REQUIRED_IGNORES: dict[str, list[str]] = {
    ".env*": [".env", ".env.local"],
    "*.pem": ["certs/server.pem"],
    "*.key": ["private.key"],
    "credentials*": ["credentials.json"],
    "*.db": ["data/pacijenti.db"],
    "*.sqlite": ["data/pacijenti.sqlite"],
    "*.log": ["app.log"],
    "logs/": ["logs/app.txt"],
    "exports/": ["exports/izvoz.csv"],
    "patient_data/": ["patient_data/pacijenti.csv"],
    "build/": ["build/izlaz.txt"],
    ".venv/": [".venv/pyvenv.cfg"],
}


def _sample_paths(pattern: str) -> list[str]:
    p = pattern.lstrip("/")
    if p.endswith("/"):
        return [p.replace("*", "primer") + "primer.txt"]
    return [p.replace("*", "primer")]


def gitignore_files(root: Path) -> list[Path]:
    """.gitignore fajlovi od korena projekta naviše do korena git repoa (svi važe za projekat)."""
    result = []
    d = root.resolve()
    while True:
        if (d / ".gitignore").is_file():
            result.append(d / ".gitignore")
        if (d / ".git").exists() or d.parent == d:
            break
        d = d.parent
    return list(reversed(result))  # od korena repoa ka projektu (kasnija pravila imaju prednost)


def _rule_matches(pattern: str, path: str) -> bool:
    dir_only = pattern.endswith("/")
    p = pattern.rstrip("/")
    anchored = "/" in p
    p = p.lstrip("/")
    parts = path.split("/")
    n = len(parts)
    if anchored:
        for i in range(1, n + 1):
            if (not dir_only or i < n) and fnmatch.fnmatchcase("/".join(parts[:i]), p):
                return True
        return False
    return any(fnmatch.fnmatchcase(comp, p) and (not dir_only or i < n - 1) for i, comp in enumerate(parts))


def is_ignored(path: str, rules: list[tuple[str, str]]) -> bool:
    """rules: (prefiks foldera .gitignore-a u odnosu na projekat, pravilo). Poslednje pravilo pobeđuje."""
    ignored = False
    for base, raw in rules:
        neg = raw.startswith("!")
        pat = raw[1:] if neg else raw
        rel = f"{base}/{path}" if base else path
        if _rule_matches(pat, rel):
            ignored = not neg
    return ignored


def load_rules(root: Path) -> tuple[list[tuple[str, str]], list[Path]]:
    files = gitignore_files(root)
    rules = []
    for gi in files:
        base = root.resolve().relative_to(gi.parent).as_posix()
        base = "" if base == "." else base
        for line in gi.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                rules.append((base, line))
    return rules, files


@register("security.gitignore")
def gitignore(project) -> CheckOutcome:
    root = Path(project.root)
    rules, files = load_rules(root)
    if not files:
        return CheckOutcome(False, ["Nema .gitignore fajla (ni u projektu ni u korenu repoa)"])

    required = dict(REQUIRED_IGNORES)
    for pat in privacy_settings(project).get("gitignore_required") or []:
        required[pat] = _sample_paths(pat)

    missing = [pat for pat, samples in required.items() if not all(is_ignored(s, rules) for s in samples)]
    shown = [str(f.relative_to(files[0].parent)) if f != files[0] else f.name for f in files]
    details = [f"Pregledano: {', '.join(shown)}", f"Obaveznih unosa: {len(required)}"]
    if missing:
        return CheckOutcome(False, [f"Nedostaje u .gitignore: {', '.join(missing)}"] + details)
    return CheckOutcome(True, details + ["Svi obavezni unosi su ignorisani"], shown)
