"""medcomply check <projekat> [--json izlaz.json] [--strict]

Izlazni kod: 1 ako je neka kritična kontrola PALA ili GREŠKA (gate za merge);
sa --strict i ako bilo koja kontrola nije u redu (NIJE PROVERENO, POTREBNA POTVRDA …)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .engine import evaluate
from .profiles import available_profiles, load_profile
from .project import load_project
from .report import to_html, to_json, to_text


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    ap = argparse.ArgumentParser(prog="medcomply", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    chk = sub.add_parser("check", help="proveri projekat prema izabranim profilima")
    chk.add_argument("project", type=Path, help="koren projekta (sa compliance.yaml)")
    chk.add_argument("--json", type=Path, help="upiši izveštaj (paket dokaza) u JSON")
    chk.add_argument("--html", type=Path, help="upiši HTML izveštaj sa traceability matricom")
    chk.add_argument("--strict", action="store_true", help="pad i na otvorenim stavkama")

    sub.add_parser("profiles", help="spisak dostupnih profila")

    lk = sub.add_parser("lock", help="zaključan spisak verzija zavisnosti (SBOM) za Python projekat")
    lk.add_argument("project", type=Path, help="koren projekta (sa compliance.yaml i pyproject.toml)")

    rv = sub.add_parser("review", help="Claude review agent nad diff-om (neuronski deo pipeline-a)")
    rv.add_argument("project", type=Path, help="koren projekta (sa compliance.yaml)")
    rv.add_argument("--base", required=True, help="git referenca sa kojom se poredi (npr. origin/main)")
    rv.add_argument("--out", type=Path, help="gde se upisuje zapis review-a (podrazumevano build/review/)")

    args = ap.parse_args(argv)

    if args.cmd == "profiles":
        for pid in available_profiles():
            p = load_profile(pid)
            print(f"{pid:<12} {len(p.controls):>3} kontrola  {p.name}")
        return 0

    if args.cmd == "lock":
        from .lock import write_lock
        path = write_lock(load_project(args.project))
        print(f"Zapisano: {path}")
        return 0

    if args.cmd == "review":
        from .reviewer.agent import run_review
        return run_review(load_project(args.project), base=args.base, out=args.out)

    report = evaluate(load_project(args.project))
    print(to_text(report))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(to_json(report), encoding="utf-8")
        print(f"\nIzveštaj: {args.json}")
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(to_html(report), encoding="utf-8")
        print(f"HTML izveštaj: {args.html}")
    if report.blocking or (args.strict and report.open_items):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
