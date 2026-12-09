"""Uvozi DDInter CSV fajlove u SQLite bazu.

    python scripts/import_ddinter.py [--data data] [--out build/ddinter.db]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from bezbedan_recept.importer import build_database  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="build/ddinter.db")
    args = ap.parse_args()

    stats = build_database(Path(args.data), Path(args.out))
    print(f"Baza: {args.out}")
    print(f"  verzija podataka : {stats.data_version}")
    print(f"  fajlova / redova : {stats.files} / {stats.rows}")
    print(f"  lekova / parova  : {stats.drugs} / {stats.pairs}")
    print(f"  konflikti nivoa  : {stats.level_conflicts} (zadržan najteži nivo)")
    print(f"  sinonima / hrana : {stats.synonyms} / {stats.food}")
    for u in stats.unresolved:
        print(f"  UPOZORENJE nije nađen generički naziv: {u}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
