"""Pregled izmena: zapis AI review-a (ai-sdlc, EU AI Act čl. 12 analogno) i ljudsko odobrenje
(IEC 62304 5.5.3/5.5.4, Part 11 §11.50, ai-sdlc).

review.human_approval ima dva dela:
1. git (svuda): istorija glavne grane od tačke usvajanja sadrži samo spajanja pull requestova
   (merge "Merge pull request #N" ili squash "… (#N)") – nema direktnog push-a;
2. GitHub API (u CI-ju, uz GITHUB_TOKEN): PR je odobrio neko ko nije autor.
Van CI-ja drugi deo ne može da se proveri → NIJE PROVERENO (sa rezultatom prvog dela u poruci).
"""
from __future__ import annotations

import json
import os
import re
import urllib.request

from ..evidence import EvidenceError, git
from ..models import CheckOutcome, NotVerified
from ..project import Project
from ..registry import register
from ..reviewer.agent import record_path
from .traceability import _listed

_PR_MERGE = re.compile(r"^Merge pull request #(\d+)")
_PR_SQUASH = re.compile(r"\(#(\d+)\)\s*$")


@register("ai.review_recorded")
def review_recorded(project: Project) -> CheckOutcome:
    path = record_path(project)
    if not path.exists():
        raise NotVerified("Review agent nije pokrenut za ovu izmenu (pokreće se u CI-ju na pull requestu: "
                          "medcomply review <projekat> --base origin/main)")
    record = json.loads(path.read_text(encoding="utf-8"))
    head = git(project, "rev-parse", "HEAD").strip()
    rel = path.relative_to(project.root).as_posix()
    if record.get("head") != head:
        raise NotVerified(f"Zapis review-a je za commit {str(record.get('head'))[:7]}, a trenutni je {head[:7]}")
    status = record.get("status")
    if status == "skipped":
        raise NotVerified(f"Review nije urađen: {record.get('reason')}")
    if status == "blocked":
        return CheckOutcome(False, ["Guard rail: diff sadrži " + ", ".join(record.get("guard_rail", [])) +
                                    " – nije poslat AI-u; ukloni podatke"], [rel])
    if status != "completed" or not record.get("model") or not isinstance(record.get("findings"), list):
        return CheckOutcome(False, [f"Zapis review-a je nepotpun (status={status})"], [rel])
    f = record["findings"]
    counts = {s: sum(1 for x in f if x.get("severity") == s) for s in ("blocker", "major", "minor")}
    details = [f"Model {record['model']}: {counts['blocker']} blocker, {counts['major']} major, "
               f"{counts['minor']} minor (savet; odluku donosi čovek)"]
    details += [f"blocker: {x.get('file')} – {x.get('title')}" for x in f if x.get("severity") == "blocker"][:5]
    return CheckOutcome(True, details, [rel, rel.replace(".json", ".md")])


def _review_settings(project: Project) -> dict:
    return project.settings.get("review") or {}


def main_branch_ref(project: Project) -> str:
    name = _review_settings(project).get("main_branch", "main")
    for ref in (f"refs/remotes/origin/{name}", f"refs/heads/{name}"):
        try:
            git(project, "rev-parse", "--verify", "--quiet", ref)
            return ref
        except EvidenceError:
            continue
    raise EvidenceError(f"Glavna grana '{name}' ne postoji ni lokalno ni na origin-u")


def main_history(project: Project) -> tuple[list[tuple[str, str, int | None]], str | None]:
    """(sha, naslov, broj PR-a ili None) za commitove glavne grane (first-parent) od tačke usvajanja."""
    since = _review_settings(project).get("since") or project.settings.get("traceability_since")
    ref = main_branch_ref(project)
    rev = f"{since}..{ref}" if since else ref
    raw = git(project, "log", "--first-parent", "--format=%H%x1f%s", rev)
    rows = []
    for line in raw.splitlines():
        sha, subject = line.split("\x1f", 1)
        m = _PR_MERGE.match(subject) or _PR_SQUASH.search(subject)
        rows.append((sha, subject, int(m.group(1)) if m else None))
    return rows, since


def _github(path: str) -> object:
    token = os.environ["GITHUB_TOKEN"]
    url = f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}{path}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}",
                                               "Accept": "application/vnd.github+json",
                                               "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as resp:  # greška mreže/API-ja se ne guta → ERROR
        return json.loads(resp.read().decode("utf-8"))


def pr_approval(repo: str, number: int) -> tuple[bool, str]:
    pr = _github(f"/repos/{repo}/pulls/{number}")
    author = pr["user"]["login"]
    latest: dict[str, str] = {}
    for review in _github(f"/repos/{repo}/pulls/{number}/reviews?per_page=100"):
        login = (review.get("user") or {}).get("login")
        if login and login != author and review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[login] = review["state"]
    approvers = sorted(u for u, s in latest.items() if s == "APPROVED")
    if approvers:
        return True, f"PR #{number} (autor {author}) odobrio: {', '.join(approvers)}"
    return False, f"PR #{number} (autor {author}) nema odobrenje osobe koja nije autor"


def current_pr_number() -> int | None:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        event = json.load(fh)
    pr = event.get("pull_request") or {}
    return pr.get("number")


@register("review.human_approval")
def human_approval(project: Project) -> CheckOutcome:
    history, since = main_history(project)
    scope = f"od {since[:7]}" if since else "od prvog commita"
    direct = [f"{sha[:7]} {subject}" for sha, subject, pr in history if pr is None]
    if direct:
        return CheckOutcome(False, [f"Direktan commit u glavnu granu ({scope}), bez pull requesta:"]
                            + _listed(direct, "  "), ["git log --first-parent"])
    git_ok = f"Glavna grana {scope}: {len(history)} izmena, sve kroz pull request"

    repo = os.environ.get("GITHUB_REPOSITORY")
    if not (repo and os.environ.get("GITHUB_TOKEN")):
        raise NotVerified(git_ok + "; odobrenja se proveravaju u CI-ju (GitHub API)")

    current = current_pr_number()
    numbers = [current] if current else sorted({pr for _, _, pr in history if pr})
    results = [pr_approval(repo, n) for n in numbers]
    details = [git_ok] + [msg for _, msg in results]
    passed = all(ok for ok, _ in results)
    return CheckOutcome(passed, details, ["git log --first-parent", "GitHub API: pull request reviews"])
