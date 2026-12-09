"""Pravi golden testove direktno iz SIROVIH DDInter CSV fajlova.

Namerno ne koristi kod aplikacije (importer/repository): očekivani nivo mora da
dolazi iz izvora istine, a ne iz koda koji testiramo.

    python scripts/generate_golden.py [--data data] [--per-level 125] [--negatives 50]

Izlaz: tests/golden/golden_pairs.csv
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

RANK = {"Minor": 1, "Unknown": 2, "Moderate": 3, "Major": 4}


def load_pairs(ddi_dir: Path):
    pairs: dict[tuple[str, str], str] = {}
    names: dict[str, str] = {}
    for path in sorted(ddi_dir.glob("*.csv")):
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                a, b = row["DDInterID_A"].strip(), row["DDInterID_B"].strip()
                if not a or not b or a == b:
                    continue
                names.setdefault(a, row["Drug_A"].strip())
                names.setdefault(b, row["Drug_B"].strip())
                level = row["Level"].strip().capitalize()
                level = level if level in RANK else "Unknown"
                key = tuple(sorted((a, b)))
                if key not in pairs or RANK[level] > RANK[pairs[key]]:
                    pairs[key] = level
    return pairs, names


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="tests/golden/golden_pairs.csv")
    ap.add_argument("--per-level", type=int, default=125)
    ap.add_argument("--negatives", type=int, default=50)
    ap.add_argument("--seed", type=int, default=20261209)
    args = ap.parse_args()

    data = Path(args.data)
    pairs, names = load_pairs(data / "ddinter")
    if not pairs:
        print("Nema DDInter podataka – prvo scripts/download_ddinter.py", file=sys.stderr)
        return 1
    rng = random.Random(args.seed)

    by_level: dict[str, list] = {}
    for key, level in pairs.items():
        by_level.setdefault(level, []).append(key)

    rows = []
    for level in sorted(by_level):
        keys = sorted(by_level[level])
        for a, b in rng.sample(keys, min(args.per_level, len(keys))):
            # nasumično obrnut redosled: test proverava i da je A+B == B+A
            if rng.random() < 0.5:
                a, b = b, a
            rows.append((a, names[a], b, names[b], level))

    # negativni primeri: oba leka u bazi, par nije zabeležen
    ids = sorted(names)
    neg = set()
    while len(neg) < args.negatives:
        a, b = rng.sample(ids, 2)
        if tuple(sorted((a, b))) not in pairs:
            neg.add((a, b))
    for a, b in sorted(neg):
        rows.append((a, names[a], b, names[b], "NONE"))

    version = (data / "DATA_VERSION").read_text(encoding="utf-8").strip()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        fh.write(f"# data_version={version}; seed={args.seed}; source=DDInter raw CSV\n")
        w = csv.writer(fh)
        w.writerow(["id_a", "name_a", "id_b", "name_b", "expected_level"])
        w.writerows(rows)
    counts = {lvl: sum(1 for r in rows if r[4] == lvl) for lvl in sorted({r[4] for r in rows})}
    print(f"{len(rows)} golden parova -> {out}  {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
