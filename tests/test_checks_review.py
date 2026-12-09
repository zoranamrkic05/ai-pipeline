"""Testovi: control_evidence, dokumenti, SOUP, release, Claude review agent (bez poziva API-ja) i odobrenja."""
import json
import subprocess

import pytest

from medcomply.checks import mapped, review, supply
from medcomply.engine import evaluate
from medcomply.models import Control, NotVerified, Profile, Severity, Status, Verification
from medcomply.project import load_project
from medcomply.reviewer import agent

CONFIG = """
project: {name: Test, safety_class: C, intended_use: test}
profiles: [iec62304]
paths:
  requirements: requirements.md
  test_results: build/test_results.json
settings:
  requirement_id_pattern: 'REQ-\\d{2}'
  control_evidence:
    audit.trail_tested: [REQ-01]
    oversight.human_final_decision: [REQ-02]
    privacy.retention: [REQ-09]
  documents:
    docs.dpia: docs/dpia.md
"""

REQUIREMENTS = """
| ID | Zahtev | Kriterijum |
|----|--------|------------|
| REQ-01 | Beleži svaku proveru | Zapis postoji |
| REQ-02 | Lekar odlučuje | Bez potvrde nema izdavanja |

## Checklist za review
1. Da li se greška tiho preskače?
2. Da li se nivo rizika ublažava?
"""

DOC = "# DPIA\n\n" + "Opis obrade, nužnost, rizici i mere zaštite podataka. " * 10


@pytest.fixture()
def project(tmp_path):
    (tmp_path / "compliance.yaml").write_text(CONFIG, encoding="utf-8")
    (tmp_path / "requirements.md").write_text(REQUIREMENTS, encoding="utf-8")
    (tmp_path / "build").mkdir()
    tests = {"t::a": {"reqs": ["REQ-01"], "outcome": "passed"},
             "t::b": {"reqs": ["REQ-02"], "outcome": "failed"}}
    (tmp_path / "build" / "test_results.json").write_text(
        json.dumps({"meta": {}, "tests": tests}), encoding="utf-8")
    return load_project(tmp_path)


# ---- engine: NotVerified ------------------------------------------------------------------------

def test_not_verified_signal_becomes_not_verified_status(project):
    control = Control(id="T-1", profile="t", clause="1", title="t", description="d",
                      severity=Severity.CRITICAL, verification=Verification.AUTOMATED, check="x.y")

    def fn(p):
        raise NotVerified("nema konteksta")
    r = evaluate(project, [Profile("t", "T", "s", "s", (control,))], lookup=lambda _: fn).results[0]
    assert r.status is Status.NOT_VERIFIED and r.details == ["nema konteksta"] and not r.blocking


# ---- control_evidence ---------------------------------------------------------------------------

def test_control_proven_by_passing_requirement_tests(project):
    out = mapped.check_by_requirement_tests(project, "audit.trail_tested")
    assert out.passed and "REQ-01" in out.details[0]


def test_control_with_failing_requirement_test_fails(project):
    out = mapped.check_by_requirement_tests(project, "oversight.human_final_decision")
    assert not out.passed and "REQ-02" in out.details[0]


def test_control_mapped_to_unknown_requirement_fails(project):
    assert not mapped.check_by_requirement_tests(project, "privacy.retention").passed


def test_unmapped_control_is_not_verified(project):
    with pytest.raises(NotVerified):
        mapped.check_by_requirement_tests(project, "security.access_control_tested")


# ---- dokumenti ------------------------------------------------------------------------------------

def test_document_checks(project, tmp_path):
    with pytest.raises(NotVerified):
        mapped.check_document(project, "docs.privacy_notice")      # nije navedeno u settings.documents
    assert not mapped.check_document(project, "docs.dpia").passed   # fajl ne postoji
    (tmp_path / "docs").mkdir()
    doc = tmp_path / "docs" / "dpia.md"
    doc.write_text("# DPIA\nkratko", encoding="utf-8")
    assert not mapped.check_document(project, "docs.dpia").passed   # prekratak
    doc.write_text(DOC + "\nRok čuvanja: TODO", encoding="utf-8")
    assert not mapped.check_document(project, "docs.dpia").passed   # nepopunjen deo
    doc.write_text(DOC, encoding="utf-8")
    assert mapped.check_document(project, "docs.dpia").passed


# ---- SOUP i release -----------------------------------------------------------------------------

PYPROJECT = '[project]\nname = "x"\nversion = "1.2.0"\ndependencies = ["FastAPI>=0.1", "uvicorn"]\n'


def test_soup_inventory(project, tmp_path):
    with pytest.raises(NotVerified):
        supply.soup_inventory(project)                               # nema pyproject.toml
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert not supply.soup_inventory(project).passed                 # nema lock fajla
    lock = tmp_path / "requirements.lock"
    lock.write_text("# h\nfastapi==0.115.0\nstarlette==0.40.0\n", encoding="utf-8")
    out = supply.soup_inventory(project)
    assert not out.passed and "uvicorn" in out.details[0]            # direktna zavisnost fali
    lock.write_text("fastapi==0.115.0\nuvicorn>=0.30\n", encoding="utf-8")
    assert not supply.soup_inventory(project).passed                 # nije tačno zaključano
    lock.write_text("fastapi==0.115.0\nuvicorn==0.30.1\n", encoding="utf-8")
    assert supply.soup_inventory(project).passed


def test_release_versioned(project, tmp_path):
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    assert not supply.release_versioned(project).passed
    ch = tmp_path / "CHANGELOG.md"
    ch.write_text("# Istorija\n\n## 1.2.0\n- novo\n\n## 1.1.0\n### Poznate anomalije\n- staro\n", encoding="utf-8")
    assert not supply.release_versioned(project).passed              # anomalije su u drugoj verziji
    ch.write_text("# Istorija\n\n## 1.2.0\n- novo\n### Poznate anomalije\n- nema\n", encoding="utf-8")
    assert supply.release_versioned(project).passed


# ---- git pomoćne funkcije ---------------------------------------------------------------------------

def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), "-c", "user.name=Tester", "-c", "user.email=t@example.invalid",
                           *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(root, message, name="f.txt", content=None):
    (root / name).write_text(content if content is not None else message, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD")


@pytest.fixture()
def repo(project, tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    base = _commit(tmp_path, "Initial")
    return tmp_path, base


# ---- review agent ---------------------------------------------------------------------------------

def test_checklist_includes_project_items(project):
    items = agent.build_checklist(project)
    assert items[:len(agent.BASE_CHECKLIST)] == agent.BASE_CHECKLIST
    assert "Da li se nivo rizika ublažava?" in items


FAKE_FINDINGS = {"summary": "Jedan problem.", "findings": [
    {"severity": "blocker", "checklist_item": 1, "file": "app.py", "line": 3, "title": "Prazan rezultat",
     "explanation": "Greška se pretvara u praznu listu.", "suggestion": "Podigni DataSourceError.",
     "requirement": "REQ-05"}]}


def test_review_completed_is_recorded(repo, monkeypatch):
    root, base = repo
    _commit(root, "Change", "app.py", "def f():\n    return []\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    sent = {}

    def fake_call(prompt):
        sent["prompt"] = prompt
        return FAKE_FINDINGS, {"model": "claude-opus-5-5", "stop_reason": "end_turn", "usage": {}}
    monkeypatch.setattr(agent, "call_claude", fake_call)
    project = load_project(root)
    assert agent.run_review(project, base=base) == 0
    record = json.loads((root / "build/review/review.json").read_text(encoding="utf-8"))
    assert record["status"] == "completed" and record["head"] == _git(root, "rev-parse", "HEAD")
    assert "return []" in sent["prompt"] and "REQ-01" in sent["prompt"]
    assert "blocker" in (root / "build/review/review.md").read_text(encoding="utf-8")
    out = review.review_recorded(project)
    assert out.passed and "1 blocker" in out.details[0]


def test_review_blocks_personal_data_before_sending(repo, monkeypatch):
    root, base = repo
    email = "ana.petrovic" + "@" + "gmail.com"   # sastavljeno u testu, da skener repoa ne prijavi ovaj fajl
    _commit(root, "Add contact", "contacts.txt", f"kontakt: {email}\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    monkeypatch.setattr(agent, "call_claude", lambda prompt: pytest.fail("diff sa ličnim podacima ne sme da ode AI-u"))
    project = load_project(root)
    agent.run_review(project, base=base)
    record = json.loads((root / "build/review/review.json").read_text(encoding="utf-8"))
    assert record["status"] == "blocked" and "e-mail adresa" in record["guard_rail"]
    assert email not in json.dumps(record)                       # vrednost se ne beleži
    assert not review.review_recorded(project).passed


def test_review_without_api_key_is_skipped(repo, monkeypatch):
    root, base = repo
    _commit(root, "Change", "app.py", "x = 1\n")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    project = load_project(root)
    agent.run_review(project, base=base)
    with pytest.raises(NotVerified):
        review.review_recorded(project)


def test_review_record_for_other_commit_is_not_verified(repo, monkeypatch):
    root, base = repo
    _commit(root, "Change", "app.py", "x = 1\n")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    monkeypatch.setattr(agent, "call_claude",
                        lambda prompt: ({"summary": "ok", "findings": []}, {"model": "m", "stop_reason": "end_turn", "usage": {}}))
    project = load_project(root)
    agent.run_review(project, base=base)
    _commit(root, "Later change", "app.py", "x = 2\n")
    with pytest.raises(NotVerified):
        review.review_recorded(project)


def test_missing_review_record_is_not_verified(repo):
    with pytest.raises(NotVerified):
        review.review_recorded(load_project(repo[0]))


# ---- ljudsko odobrenje ----------------------------------------------------------------------------

def _baseline_here(root):
    """Tačka usvajanja = trenutni HEAD; upis u compliance.yaml ostaje necommitovan (ulazi u sledeći commit)."""
    head = _git(root, "rev-parse", "HEAD")
    cfg = root / "compliance.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + f"  traceability_since: '{head}'\n", encoding="utf-8")
    return head


def _merge_pr(root, number, name):
    _git(root, "checkout", "-q", "-b", f"feature-{number}")
    _commit(root, f"Feature {number}", name)
    _git(root, "checkout", "-q", "main")
    _git(root, "merge", "-q", "--no-ff", f"feature-{number}", "-m", f"Merge pull request #{number} from x/feature-{number}")


def test_direct_push_to_main_fails(repo, monkeypatch):
    root, _ = repo
    _baseline_here(root)
    _commit(root, "Direct fix on main", "g.txt")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    out = review.human_approval(load_project(root))
    assert not out.passed and any("Direct fix" in d for d in out.details)


def test_pr_only_history_needs_ci_for_approvals(repo, monkeypatch):
    root, _ = repo
    _baseline_here(root)
    _merge_pr(root, 3, "h.txt")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    with pytest.raises(NotVerified) as e:
        review.human_approval(load_project(root))
    assert "sve kroz pull request" in str(e.value)

    monkeypatch.setenv("GITHUB_TOKEN", "test-placeholder")
    monkeypatch.setenv("GITHUB_REPOSITORY", "org/repo")
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    monkeypatch.setattr(review, "pr_approval", lambda repo_, n: (n == 3, f"PR #{n}"))
    assert review.human_approval(load_project(root)).passed
    monkeypatch.setattr(review, "pr_approval", lambda repo_, n: (False, f"PR #{n} nema odobrenje"))
    assert not review.human_approval(load_project(root)).passed


def test_pr_approval_ignores_author_and_uses_latest_state(monkeypatch):
    responses = {
        "/repos/o/r/pulls/7": {"user": {"login": "ana"}},
        "/repos/o/r/pulls/7/reviews?per_page=100": [
            {"user": {"login": "ana"}, "state": "APPROVED"},          # autor ne može sam sebi
            {"user": {"login": "maja"}, "state": "APPROVED"},
            {"user": {"login": "maja"}, "state": "CHANGES_REQUESTED"},  # kasnije povukla odobrenje
        ],
    }
    monkeypatch.setattr(review, "_github", lambda path: responses[path])
    ok, msg = review.pr_approval("o/r", 7)
    assert not ok and "nema odobrenje" in msg
    responses["/repos/o/r/pulls/7/reviews?per_page=100"].append({"user": {"login": "maja"}, "state": "APPROVED"})
    ok, msg = review.pr_approval("o/r", 7)
    assert ok and "maja" in msg


def test_lock_resolves_installed_dependencies_transitively():
    from medcomply.lock import LockError, resolve
    pins = resolve(["pytest>=8"])
    assert "pytest" in pins and "pluggy" in pins          # tranzitivna zavisnost
    with pytest.raises(LockError):
        resolve(["paket-koji-ne-postoji-xyz"])
