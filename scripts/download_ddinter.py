"""Preuzima DDInter CSV fajlove lek-lek u data/ddinter/.

DDInter objavljuje podatke po ATC grupama (A, B, D, H, L, P, R, V).
Licenca: CC BY-NC-SA 4.0 – samo nekomercijalna upotreba (hakaton/prototip).

    python scripts/download_ddinter.py [--base-url URL] [--out data/ddinter]
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

DEFAULT_BASE = "https://ddinter.scbdd.com/static/media/download"
CODES = ["A", "B", "D", "H", "L", "P", "R", "V"]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=DEFAULT_BASE)
    ap.add_argument("--out", default="data/ddinter")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = []
    for code in CODES:
        name = f"ddinter_downloads_code_{code}.csv"
        url = f"{args.base_url}/{name}"
        print(f"-> {url}")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "bezbedan-recept-data-sync"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
        except Exception as exc:  # prijavljujemo i nastavljamo, ali exit code je != 0
            print(f"   GREŠKA: {exc}", file=sys.stderr)
            failed.append(name)
            continue
        if not body.lstrip().lower().startswith(b"ddinterid"):
            print(f"   GREŠKA: neočekivan sadržaj (nije DDInter CSV)", file=sys.stderr)
            failed.append(name)
            continue
        (out / name).write_bytes(body)
        print(f"   OK ({len(body) / 1e6:.1f} MB)")
    if failed:
        print(f"Neuspešno: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
