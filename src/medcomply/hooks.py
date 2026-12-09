"""Git hook-ovi medcomply-ja (prvi korak pipeline-a, pre CI-ja).

    python -m medcomply.hooks pre-commit   # fajlovi u commitu (sadržaj iz indeksa)
    python -m medcomply.hooks scan          # svi fajlovi koje git prati (koristi CI)

Proverava tajne (GDPR čl. 32, HIPAA §164.312) i podatke o pacijentima (GDPR čl. 9, HIPAA §164.514)
istim pravilima kao provere security.no_secrets i privacy.no_personal_data_in_repo. Izlazni kod 1
blokira commit. Instalacija: `git config core.hooksPath scripts/hooks`.
"""
from __future__ import annotations

import subprocess
import sys

from .checks.privacy import find_personal_data, pii_columns
from .checks.security import find_secrets, is_secret_file

MAX_PER_FILE = 5


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def staged_files() -> list[str]:
    out = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def tracked_files() -> list[str]:
    return [p for p in _git("ls-files", "-z").decode("utf-8", "replace").split("\0") if p]


def scan(paths: list[str], read) -> list[str]:
    """Nalazi za date putanje; read(path) vraća bajtove. Vrednosti se nikad ne ispisuju."""
    findings: list[str] = []
    for path in paths:
        if is_secret_file(path):
            findings.append(f"{path}: fajl sa tajnama ne sme u repo (GDPR čl. 32)")
            continue
        data = read(path)
        if b"\0" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        hits = [(no, f"{kind} (GDPR čl. 32)") for no, kind in find_secrets(text)]
        hits += [(no, f"{kind} (GDPR čl. 9)") for no, kind in find_personal_data(text)]
        if path.lower().endswith((".csv", ".tsv")):
            cols = pii_columns(text)
            if cols:
                findings.append(f"{path}: tabela sa kolonama ličnih podataka ({', '.join(cols)}) (GDPR čl. 9)")
        for no, kind in sorted(hits)[:MAX_PER_FILE]:
            findings.append(f"{path}:{no}: {kind}")
        if len(hits) > MAX_PER_FILE:
            findings.append(f"{path}: još {len(hits) - MAX_PER_FILE} nalaza")
    return findings


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = sys.argv[1:] if argv is None else argv
    mode = args[0] if args else "pre-commit"
    if mode == "pre-commit":
        paths = staged_files()
        findings = scan(paths, lambda p: _git("show", f":{p}"))  # sadržaj koji zaista ulazi u commit
    elif mode == "scan":
        paths = tracked_files()
        findings = scan(paths, lambda p: open(p, "rb").read())
    else:
        print(f"Nepoznata komanda '{mode}' (pre-commit | scan)", file=sys.stderr)
        return 2

    if findings:
        print(f"medcomply: blokirano – {len(findings)} nalaza u {len(paths)} fajlova:", file=sys.stderr)
        for f in findings:
            print(f"  ⛔ {f}", file=sys.stderr)
        print("Ukloni tajne/podatke pacijenata (test podaci moraju biti izmišljeni). Ako je nalaz svesno\n"
              "dozvoljen (npr. dokumentacija formata), dodaj 'medcomply: ignore' u taj red – vidi ga revizor.",
              file=sys.stderr)
        return 1
    print(f"medcomply: {len(paths)} fajlova bez tajni i podataka o pacijentima")
    return 0


if __name__ == "__main__":
    sys.exit(main())
