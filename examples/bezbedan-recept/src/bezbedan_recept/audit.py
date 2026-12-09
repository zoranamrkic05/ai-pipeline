"""Audit log (REQ-08): ko, kada, rezultat, verzija podataka."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class AuditLog:
    # REQ-08
    def __init__(self, path: str | Path = ":memory:"):
        self._con = sqlite3.connect(str(path), check_same_thread=False)
        self._con.execute(
            "CREATE TABLE IF NOT EXISTS audit_log ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user TEXT NOT NULL,"
            " action TEXT NOT NULL, drugs TEXT NOT NULL, status TEXT NOT NULL,"
            " result TEXT NOT NULL, justification TEXT, data_version TEXT NOT NULL)")
        # REQ-11: zapis se ne menja i ne briše – baza odbija UPDATE i DELETE i kad zaobiđu API
        self._con.executescript(
            "CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log"
            " BEGIN SELECT RAISE(ABORT, 'Audit log se ne menja (REQ-11)'); END;"
            "CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log"
            " BEGIN SELECT RAISE(ABORT, 'Audit log se ne briše (REQ-11)'); END;")
        self._con.commit()

    # REQ-08: upis ne sme tiho da padne – izuzetak se propagira
    def record(self, *, user: str, action: str, drugs: list[str], status: str,
               result: dict, data_version: str, justification: str | None = None) -> int:
        if not user:
            raise ValueError("Audit zapis zahteva korisnika (ko je radio proveru)")
        cur = self._con.execute(
            "INSERT INTO audit_log(ts, user, action, drugs, status, result, justification, data_version)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (datetime.now(timezone.utc).isoformat(), user, action,
             json.dumps(drugs, ensure_ascii=False), status,
             json.dumps(result, ensure_ascii=False), justification, data_version))
        self._con.commit()
        return cur.lastrowid

    # REQ-11: samo čitanje (pregled i izvoz); API nema operaciju izmene ni brisanja
    def entries(self) -> list[dict]:
        cur = self._con.execute("SELECT * FROM audit_log ORDER BY id")
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
