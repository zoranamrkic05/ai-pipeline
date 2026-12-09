"""HTTP API i ekran za lekara (REQ-03 … REQ-11).

Pokretanje (iz examples/bezbedan-recept):
    ../../.venv/Scripts/uvicorn bezbedan_recept.api:app --reload

Putanje se mogu promeniti promenljivama okruženja BEZBEDAN_RECEPT_DB, BEZBEDAN_RECEPT_AUDIT_DB
i BEZBEDAN_RECEPT_USERS. API ne poziva nijedan spoljni servis i ne prima podatke o pacijentu
(GDPR čl. 5(1)(c)): telo zahteva sadrži samo nazive lekova i obrazloženje lekara.
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .audit import AuditLog
from .prescription import PrescriptionBlocked, PrescriptionService
from .presentation import match_to_dict, report_to_dict
from .repository import DataSourceError, SQLiteRepository

ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = Path(__file__).parent / "static"
DEFAULT_DB = ROOT / "build" / "ddinter.db"
DEFAULT_AUDIT_DB = ROOT / "build" / "audit.db"
DEFAULT_USERS = ROOT / "config" / "demo_users.csv"

USER_HEADER = "X-Demo-User"
ROLE_DOCTOR = "lekar"
ROLE_NURSE = "sestra"
ROLES = {ROLE_DOCTOR: "Lekar", ROLE_NURSE: "Medicinska sestra"}
USER_FIELDS = ["user_id", "display_name", "role"]
MAX_ITEMS = 30

_SECURITY_HEADERS = {
    # ekran ne učitava ništa spolja i ne šalje podatke nikome osim ovom API-ju
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                                "base-uri 'none'; form-action 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


# ---- korisnici i uloge (REQ-10) ----------------------------------------------------------------

@dataclass(frozen=True)
class User:
    user_id: str
    display_name: str
    role: str

    @property
    def can_issue(self) -> bool:
        return self.role == ROLE_DOCTOR

    def to_dict(self) -> dict:
        return {"user_id": self.user_id, "display_name": self.display_name, "role": self.role,
                "role_label": ROLES[self.role], "can_issue": self.can_issue}


# REQ-10: demo korisnici iz fajla – samo ID, ime za prikaz i uloga. Fajl sa drugim kolonama
# (npr. lozinka, token) se odbija: u produkciji identitet daje SSO klinike, ne ovaj fajl.
def load_users(path: str | Path) -> dict[str, User]:
    with Path(path).open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != USER_FIELDS:
            raise ValueError(f"Fajl korisnika {path} mora imati tačno kolone {USER_FIELDS}")
        users: dict[str, User] = {}
        for row in reader:
            user = User(row["user_id"].strip(), row["display_name"].strip(), row["role"].strip())
            if not user.user_id or user.role not in ROLES:
                raise ValueError(f"Neispravan red u fajlu korisnika {path}: uloga mora biti {sorted(ROLES)}")
            users[user.user_id] = user
    if not users:
        raise ValueError(f"Fajl korisnika {path} je prazan")
    return users


# ---- zahtevi --------------------------------------------------------------------------------------

class Item(BaseModel):
    """Stavka recepta: naziv kako ga je lekar uneo i, ako je potvrdio kandidata, ID leka."""
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=200)
    drug_id: str | None = Field(default=None, min_length=1, max_length=64)

    def entry(self):
        return (self.query, self.drug_id) if self.drug_id else self.query


class CheckRequest(BaseModel):
    # extra="forbid": API ne prima podatke koje ne traži (GDPR čl. 5(1)(c) – minimizacija)
    model_config = ConfigDict(extra="forbid")
    items: list[Item] = Field(max_length=MAX_ITEMS)


class IssueRequest(CheckRequest):
    justification: str | None = Field(default=None, max_length=2000)


# REQ-10: svaki API zahtev mora imati poznatog korisnika (401), a uloga mora da dozvoljava radnju (403)
def current_user(request: Request,
                 x_demo_user: Annotated[str | None, Header(alias=USER_HEADER)] = None) -> User:
    if not x_demo_user:
        raise HTTPException(status_code=401, detail="Korisnik nije identifikovan. Izaberite korisnika.",
                            headers={"WWW-Authenticate": USER_HEADER})
    user = request.app.state.users.get(x_demo_user)
    if user is None:
        raise HTTPException(status_code=401, detail="Nepoznat korisnik.",
                            headers={"WWW-Authenticate": USER_HEADER})
    return user


# REQ-10: uloga se čita iz fajla korisnika, ne od klijenta
def require_role(*roles: str):
    def dependency(user: Annotated[User, Depends(current_user)]) -> User:
        if user.role not in roles:
            allowed = ", ".join(ROLES[r] for r in roles)
            raise HTTPException(status_code=403,
                                detail=f"Uloga „{ROLES[user.role]}“ ne može ovu radnju (dozvoljeno: {allowed}).")
        return user
    return dependency


AnyRole = Annotated[User, Depends(require_role(ROLE_DOCTOR, ROLE_NURSE))]
Doctor = Annotated[User, Depends(require_role(ROLE_DOCTOR))]


# ---- pozadina (baza i audit se otvaraju pri prvom zahtevu) ---------------------------------------

class Backend:
    def __init__(self, db_path: str | Path, audit_path: str | Path):
        self.db_path = Path(db_path)
        self.audit_path = audit_path
        self.lock = threading.RLock()  # sqlite konekcije se dele između niti servera
        self._audit: AuditLog | None = None
        self._service: PrescriptionService | None = None

    # REQ-08, REQ-11
    def audit(self) -> AuditLog:
        if self._audit is None:
            if str(self.audit_path) != ":memory:":
                Path(self.audit_path).parent.mkdir(parents=True, exist_ok=True)
            self._audit = AuditLog(self.audit_path)
        return self._audit

    # REQ-05: nedostupna baza podiže DataSourceError (→ 503), nikad prazan rezultat
    def service(self) -> PrescriptionService:
        if self._service is None:
            self._service = PrescriptionService(SQLiteRepository(self.db_path), self.audit())
        return self._service

    def loaded_data_version(self) -> str:
        return self._service.repo.data_version() if self._service else "baza nije učitana"


def _parse_entry(entry: dict) -> dict:
    out = dict(entry)
    for key in ("drugs", "result"):
        out[key] = json.loads(out[key]) if out.get(key) else out.get(key)
    return out


# ---- aplikacija -----------------------------------------------------------------------------------

def create_app(db_path: str | Path | None = None, audit_path: str | Path | None = None,
               users_path: str | Path | None = None) -> FastAPI:
    db_path = db_path or os.environ.get("BEZBEDAN_RECEPT_DB") or DEFAULT_DB
    audit_path = audit_path or os.environ.get("BEZBEDAN_RECEPT_AUDIT_DB") or DEFAULT_AUDIT_DB
    users = load_users(users_path or os.environ.get("BEZBEDAN_RECEPT_USERS") or DEFAULT_USERS)
    backend = Backend(db_path, audit_path)

    app = FastAPI(title="Bezbedan recept", version="0.1.0",
                  description="Provera interakcija lekova na receptu (DDInter 2.0). "
                              "Podrška odluci lekara – konačnu odluku donosi lekar.")
    app.state.backend = backend
    app.state.users = users

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(_SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # REQ-05: greška izvora podataka je jasna greška (503), nikad prazan rezultat
    @app.exception_handler(DataSourceError)
    async def data_source_error(_request: Request, exc: DataSourceError):
        return JSONResponse(status_code=503, content={
            "error": "DATA_SOURCE_ERROR",
            "detail": "Baza interakcija nije dostupna – provera NIJE izvršena. "
                      "Ovo nije rezultat „bez interakcija“. Pokušajte ponovo ili proverite ručno.",
            "cause": str(exc),
        })

    # REQ-08: ako audit ne može da se upiše, provera se ne prikazuje kao uspešna
    @app.exception_handler(sqlite3.Error)
    async def audit_error(_request: Request, exc: sqlite3.Error):
        return JSONResponse(status_code=503, content={
            "error": "AUDIT_ERROR",
            "detail": "Audit log nije dostupan – zahtev nije izvršen jer ne može da se zabeleži.",
            "cause": str(exc),
        })

    # REQ-03, REQ-04: blokiran recept je odgovor 409 sa razlogom
    @app.exception_handler(PrescriptionBlocked)
    async def blocked(_request: Request, exc: PrescriptionBlocked):
        return JSONResponse(status_code=409, content={"error": "BLOCKED", "detail": str(exc)})

    # --- ekran ---
    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    # --- API ---
    # REQ-10: spisak demo korisnika je jedini zahtev bez korisnika – to je ekran za prijavu (u produkciji SSO)
    @app.get("/api/demo-users")
    def demo_users():
        return {"users": [u.to_dict() for u in users.values()],
                "note": "Demo: izmišljeni korisnici bez lozinki. U produkciji identitet daje SSO klinike."}

    @app.get("/api/me")
    def me(user: AnyRole):
        return user.to_dict()

    # REQ-09: verzija podataka je uvek vidljiva
    @app.get("/api/info")
    def info(_user: AnyRole):
        with backend.lock:
            meta = backend.service().repo.metadata()
        return {"data_version": meta.get("data_version"), "source": meta.get("source"),
                "pairs": meta.get("pairs"), "drugs": meta.get("drugs")}

    # REQ-06: prepoznavanje naziva; približan poklop vraća kandidate za potvrdu lekara
    @app.get("/api/drugs/match")
    def match_drug(_user: AnyRole, q: Annotated[str, Query(min_length=1, max_length=200)]):
        with backend.lock:
            match = backend.service().matcher.match(q)
        return match_to_dict(match)

    # REQ-01 … REQ-09: provera recepta (beleži se u audit, REQ-08)
    @app.post("/api/prescriptions/check")
    def check(body: CheckRequest, user: AnyRole):
        with backend.lock:
            report = backend.service().check([i.entry() for i in body.items], user=user.user_id)
        return report_to_dict(report)

    # REQ-03, REQ-10: izdaje samo lekar; Major bez obrazloženja → 409
    @app.post("/api/prescriptions/issue")
    def issue(body: IssueRequest, user: Doctor):
        with backend.lock:
            report = backend.service().issue([i.entry() for i in body.items], user=user.user_id,
                                             justification=body.justification)
        return {"issued": True, "issued_by": user.user_id,
                "justification": body.justification, "report": report_to_dict(report)}

    # REQ-11: pregled audit loga (samo čitanje)
    @app.get("/api/audit")
    def audit_view(_user: AnyRole, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
        with backend.lock:
            entries = backend.audit().entries()
        return {"count": len(entries), "read_only": True,
                "entries": [_parse_entry(e) for e in reversed(entries[-limit:])]}

    # REQ-11: izvoz celog audit loga u JSON; i sam izvoz se beleži
    @app.get("/api/audit/export")
    def audit_export(user: AnyRole):
        with backend.lock:
            audit = backend.audit()
            entries = audit.entries()
            exported_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            audit.record(user=user.user_id, action="audit_export", drugs=[], status="EXPORTED",
                         result={"entries": len(entries)}, data_version=backend.loaded_data_version())
        stamp = exported_at.replace(":", "").replace("-", "")[:15]
        return JSONResponse(
            content={"exported_at": exported_at, "exported_by": user.user_id, "count": len(entries),
                     "entries": [_parse_entry(e) for e in entries]},
            headers={"Content-Disposition": f'attachment; filename="audit-log-{stamp}.json"'})

    return app


app = create_app()
