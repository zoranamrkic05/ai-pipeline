"""Uvoz DDInter CSV fajlova u SQLite bazu.

Očekivani raspored ulaznog foldera:
    <data>/ddinter/*.csv          sirovi DDInter fajlovi lek-lek
                                  (kolone: DDInterID_A, Drug_A, DDInterID_B, Drug_B, Level)
    <data>/synonyms.csv           alias,generic_name   (zaštićena imena, srpski nazivi)
    <data>/food_interactions.csv  generic_name,food,level,description,management,source
    <data>/DATA_VERSION           oznaka verzije podataka (npr. data-2026-12-09)
"""

from __future__ import annotations

import csv
import hashlib
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .models import SEVERITY_RANK, Severity
from .normalize import normalize_name

SCHEMA = """
CREATE TABLE drugs (
    id        TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    name_norm TEXT NOT NULL,
    atc       TEXT
);
CREATE INDEX idx_drugs_name_norm ON drugs(name_norm);
CREATE TABLE synonyms (
    alias_norm TEXT PRIMARY KEY,
    alias      TEXT NOT NULL,
    drug_id    TEXT NOT NULL REFERENCES drugs(id)
);
-- par je uvek sačuvan kanonski: drug_a < drug_b (REQ-01: A+B == B+A)
CREATE TABLE ddi (
    drug_a     TEXT NOT NULL,
    drug_b     TEXT NOT NULL,
    level      TEXT NOT NULL,
    mechanism  TEXT,
    management TEXT,
    PRIMARY KEY (drug_a, drug_b),
    CHECK (drug_a < drug_b)
);
CREATE TABLE food (
    drug_id     TEXT NOT NULL REFERENCES drugs(id),
    food        TEXT NOT NULL,
    level       TEXT,
    description TEXT,
    management  TEXT,
    source      TEXT
);
CREATE INDEX idx_food_drug ON food(drug_id);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# DDInter kolone (sa tolerancijom na varijacije u nazivima)
_COLS = {
    "id_a": ("ddinterid_a", "ddinter_id_a", "id_a"),
    "name_a": ("drug_a", "drug a", "name_a"),
    "id_b": ("ddinterid_b", "ddinter_id_b", "id_b"),
    "name_b": ("drug_b", "drug b", "name_b"),
    "level": ("level", "severity"),
    "mechanism": ("mechanism",),
    "management": ("management", "recommendation"),
    "atc_a": ("atc_a",),
    "atc_b": ("atc_b",),
}


@dataclass
class ImportStats:
    files: int = 0
    rows: int = 0
    pairs: int = 0
    drugs: int = 0
    level_conflicts: int = 0
    synonyms: int = 0
    food: int = 0
    unresolved: list[str] = field(default_factory=list)
    data_version: str = ""


def _resolve_columns(header: list[str]) -> dict[str, int]:
    lowered = [h.strip().lower() for h in header]
    out: dict[str, int] = {}
    for key, options in _COLS.items():
        for opt in options:
            if opt in lowered:
                out[key] = lowered.index(opt)
                break
    missing = {"id_a", "name_a", "id_b", "name_b", "level"} - out.keys()
    if missing:
        raise ValueError(f"DDInter CSV nema obavezne kolone: {sorted(missing)} (header: {header})")
    return out


def parse_level(raw: str) -> Severity:
    """REQ-02: nivo se preuzima doslovno; nepoznata vrednost NIJE 'bez rizika'."""
    value = (raw or "").strip().capitalize()
    try:
        return Severity(value)
    except ValueError:
        return Severity.UNKNOWN


def iter_ddi_rows(ddi_dir: Path):
    """Generator sirovih redova iz DDInter CSV fajlova (koristi ga i generator golden testova)."""
    for path in sorted(ddi_dir.glob("*.csv")):
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            header = next(reader, None)
            if header is None:
                continue
            cols = _resolve_columns(header)
            for row in reader:
                if not row or len(row) <= max(cols.values()):
                    continue
                get = lambda k: row[cols[k]].strip() if k in cols else ""  # noqa: E731
                yield path.name, {
                    "id_a": get("id_a"), "name_a": get("name_a"),
                    "id_b": get("id_b"), "name_b": get("name_b"),
                    "level": get("level"), "mechanism": get("mechanism"),
                    "management": get("management"),
                    "atc_a": get("atc_a"), "atc_b": get("atc_b"),
                }


def _hash_inputs(data_dir: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(data_dir.rglob("*.csv")):
        h.update(path.relative_to(data_dir).as_posix().encode())
        h.update(path.read_bytes())
    return h.hexdigest()[:12]


def build_database(data_dir: Path, out_path: Path) -> ImportStats:
    data_dir = Path(data_dir)
    out_path = Path(out_path)
    ddi_dir = data_dir / "ddinter"
    if not ddi_dir.is_dir() or not any(ddi_dir.glob("*.csv")):
        raise FileNotFoundError(
            f"Nema DDInter CSV fajlova u {ddi_dir}. Pokreni scripts/download_ddinter.py."
        )

    stats = ImportStats()
    drugs: dict[str, tuple[str, str]] = {}  # id -> (name, atc)
    pairs: dict[tuple[str, str], dict] = {}

    seen_files: set[str] = set()
    for fname, r in iter_ddi_rows(ddi_dir):
        seen_files.add(fname)
        stats.rows += 1
        if not r["id_a"] or not r["id_b"] or r["id_a"] == r["id_b"]:
            continue
        drugs.setdefault(r["id_a"], (r["name_a"], r["atc_a"]))
        drugs.setdefault(r["id_b"], (r["name_b"], r["atc_b"]))
        key = tuple(sorted((r["id_a"], r["id_b"])))
        level = parse_level(r["level"])
        existing = pairs.get(key)
        if existing is None:
            pairs[key] = {"level": level, "mechanism": r["mechanism"], "management": r["management"]}
        elif existing["level"] != level:
            stats.level_conflicts += 1
            # REQ-02: kod konflikta nikad ne ublažavamo – zadržava se najteži nivo
            if SEVERITY_RANK[level] > SEVERITY_RANK[existing["level"]]:
                existing["level"] = level
    stats.files = len(seen_files)

    if out_path.exists():
        out_path.unlink()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(out_path)
    try:
        con.executescript(SCHEMA)
        con.executemany(
            "INSERT INTO drugs(id, name, name_norm, atc) VALUES (?,?,?,?)",
            [(i, n, normalize_name(n), atc or None) for i, (n, atc) in drugs.items()],
        )
        con.executemany(
            "INSERT INTO ddi(drug_a, drug_b, level, mechanism, management) VALUES (?,?,?,?,?)",
            [(a, b, p["level"].value, p["mechanism"] or None, p["management"] or None)
             for (a, b), p in pairs.items()],
        )
        stats.drugs, stats.pairs = len(drugs), len(pairs)

        by_norm = {normalize_name(n): i for i, (n, _) in drugs.items()}

        syn_path = data_dir / "synonyms.csv"
        if syn_path.exists():
            with syn_path.open(newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    alias, generic = row["alias"].strip(), row["generic_name"].strip()
                    drug_id = by_norm.get(normalize_name(generic))
                    if drug_id is None:
                        stats.unresolved.append(f"synonyms.csv: {alias} -> {generic}")
                        continue
                    con.execute(
                        "INSERT OR REPLACE INTO synonyms(alias_norm, alias, drug_id) VALUES (?,?,?)",
                        (normalize_name(alias), alias, drug_id),
                    )
                    stats.synonyms += 1

        food_path = data_dir / "food_interactions.csv"
        if food_path.exists():
            with food_path.open(newline="", encoding="utf-8-sig") as fh:
                for row in csv.DictReader(fh):
                    generic = row["generic_name"].strip()
                    drug_id = by_norm.get(normalize_name(generic))
                    if drug_id is None:
                        stats.unresolved.append(f"food_interactions.csv: {generic}")
                        continue
                    con.execute(
                        "INSERT INTO food(drug_id, food, level, description, management, source) "
                        "VALUES (?,?,?,?,?,?)",
                        (drug_id, row["food"].strip(), row.get("level", "").strip() or None,
                         row.get("description", "").strip() or None,
                         row.get("management", "").strip() or None,
                         row.get("source", "").strip() or None),
                    )
                    stats.food += 1

        version_file = data_dir / "DATA_VERSION"
        label = version_file.read_text(encoding="utf-8").strip() if version_file.exists() else "untagged"
        stats.data_version = f"{label}+{_hash_inputs(data_dir)}"
        con.executemany(
            "INSERT INTO meta(key, value) VALUES (?,?)",
            [("data_version", stats.data_version), ("source", "DDInter 2.0 (CC BY-NC-SA 4.0)"),
             ("pairs", str(stats.pairs)), ("drugs", str(stats.drugs))],
        )
        con.commit()
    finally:
        con.close()
    return stats
