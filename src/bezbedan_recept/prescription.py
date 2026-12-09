"""Provera i izdavanje recepta (F1, F3–F6; REQ-03, REQ-04, REQ-07, REQ-08)."""

from __future__ import annotations

from .audit import AuditLog
from .interactions import check_pairs
from .models import (DrugMatch, MatchStatus, OverallStatus, PairStatus, PrescriptionReport,
                     Severity)
from .name_matching import DrugMatcher
from .repository import InteractionRepository


class PrescriptionBlocked(Exception):
    """REQ-03: recept sa Major interakcijom ne može da se izda bez obrazloženja."""


class PrescriptionService:
    def __init__(self, repo: InteractionRepository, audit: AuditLog):
        self.repo = repo
        self.audit = audit
        self.matcher = DrugMatcher(repo)

    def resolve(self, entries: list[str | tuple[str, str]]) -> list[DrugMatch]:
        """Stavka je naziv ("Brufen 400") ili (naziv, drug_id) kada je lekar potvrdio kandidata."""
        out = []
        for e in entries:
            if isinstance(e, (tuple, list)):
                out.append(self.matcher.confirm(e[0], e[1]))
            else:
                out.append(self.matcher.match(e))
        return out

    def check(self, entries: list, user: str) -> PrescriptionReport:
        matches = self.resolve(entries)
        pairs = check_pairs(matches, self.repo)

        # REQ-07: lek-hrana za svaki potvrđen lek na receptu
        food = {m.drug.id: self.repo.get_food_interactions(m.drug.id)
                for m in matches if m.status == MatchStatus.CONFIRMED and m.drug}

        status = overall_status(matches, pairs)
        report = PrescriptionReport(
            status=status, matches=matches, pairs=pairs, food=food,
            data_version=self.repo.data_version(),
            requires_justification=status == OverallStatus.BLOCKED_MAJOR,
            unverified_drugs=[m.query for m in matches if m.status != MatchStatus.CONFIRMED],
        )
        # REQ-08
        self.audit.record(user=user, action="check", drugs=[m.query for m in matches],
                          status=status.value, result=report.to_dict(),
                          data_version=report.data_version)
        return report

    # REQ-03
    def issue(self, entries: list, user: str, justification: str | None = None) -> PrescriptionReport:
        report = self.check(entries, user)
        if report.requires_justification and not (justification and justification.strip()):
            raise PrescriptionBlocked(
                "Recept sadrži interakciju nivoa Major. Upišite obrazloženje da biste ga izdali.")
        # REQ-04: neproveren lek se ne izdaje "na tiho" ni kada ostali parovi imaju interakcije
        if report.unverified_drugs and not (justification and justification.strip()):
            raise PrescriptionBlocked(
                "Neki lekovi nisu provereni u bazi. Potvrdite lekove ili upišite obrazloženje.")
        if report.status == OverallStatus.EMPTY:
            raise PrescriptionBlocked("Recept je prazan.")
        # REQ-08
        self.audit.record(user=user, action="issue", drugs=[m.query for m in report.matches],
                          status=report.status.value, result=report.to_dict(),
                          data_version=report.data_version, justification=justification)
        return report


# REQ-03, REQ-04: redosled prioriteta – Major blokira; zatim neprovereno; nikad "bezbedno" ako fali podatak
def overall_status(matches: list[DrugMatch], pairs) -> OverallStatus:
    if not matches:
        return OverallStatus.EMPTY
    if any(p.status == PairStatus.INTERACTION and p.level == Severity.MAJOR for p in pairs):
        return OverallStatus.BLOCKED_MAJOR
    unverified = any(m.status != MatchStatus.CONFIRMED for m in matches) or any(
        p.status == PairStatus.NOT_VERIFIED for p in pairs)
    if any(p.status == PairStatus.INTERACTION for p in pairs):
        return OverallStatus.INTERACTIONS_FOUND
    if unverified:
        return OverallStatus.NOT_VERIFIED
    return OverallStatus.NO_INTERACTIONS_FOUND
