"""Testovi provera za traceability, testove, rizik i poreklo AI koda – nad malim izmišljenim projektom."""
import json
import subprocess

import pytest

from medcomply.checks import risk, testing, traceability
from medcomply.engine import evaluate
from medcomply.evidence import EvidenceError, build_matrix
from medcomply.models import Status
from medcomply.profiles import load_profile
from medcomply.project import load_project

CONFIG = """
project:
  name: Test
  safety_class: C
  safety_class_rationale: Greška može da povredi pacijenta.
  intended_use: test
profiles: [iec62304]
paths:
  requirements: requirements.md
  source: src
  knowledge_base_tests: tests/test_golden.py
  test_results: build/test_results.json
  risks: risks.md
settings:
  requirement_id_pattern: 'REQ-\\d{2}'
  risk_acceptance_threshold: 8
  test_record_fields: [data_version]
"""

REQUIREMENTS = """
| ID | Zahtev | Kriterijum |
|----|--------|------------|
| REQ-01 | Prvi zahtev | Prvi kriterijum |
| REQ-02 | Drugi zahtev | Drugi kriterijum |
"""

RISKS = """
## Plan upravljanja rizikom
Prag 8.

| ID | Opasnost | Sekvenca → šteta | S | P | Mere | P posle |
|----|----------|------------------|---|---|------|---------|
| RISK-01 | Opasnost 1 | → povreda | 5 | 3 | REQ-01 | 1 |
| RISK-02 | Opasnost 2 | → nelagodnost | 2 | 2 | | - |
"""

META = {"generated_at": "2026-12-10T08:00:00+00:00", "commit": "abc1234", "run_by": "tester",
        "data_version": "v1"}


def _tests(**overrides):
    tests = {
        "t::test_a": {"reqs": ["REQ-01"], "outcome": "passed", "golden": False},
        "t::test_b": {"reqs": ["REQ-02"], "outcome": "passed", "golden": False},
        "t::test_golden": {"reqs": ["REQ-01"], "outcome": "passed", "golden": True},
    }
    tests.update(overrides)
    return tests


@pytest.fixture()
def make_project(tmp_path):
    def make(config=CONFIG, requirements=REQUIREMENTS, risks=RISKS, tests=None, meta=None,
             code="# REQ-01\nx = 1\n# REQ-02\n"):
        (tmp_path / "compliance.yaml").write_text(config, encoding="utf-8")
        (tmp_path / "requirements.md").write_text(requirements, encoding="utf-8")
        (tmp_path / "risks.md").write_text(risks, encoding="utf-8")
        (tmp_path / "src").mkdir(exist_ok=True)
        (tmp_path / "src" / "app.py").write_text(code, encoding="utf-8")
        (tmp_path / "tests").mkdir(exist_ok=True)
        (tmp_path / "tests" / "test_golden.py").write_text("", encoding="utf-8")
        if tests is not False:
            (tmp_path / "build").mkdir(exist_ok=True)
            payload = {"meta": dict(META, **(meta or {})), "tests": tests if tests is not None else _tests()}
            (tmp_path / "build" / "test_results.json").write_text(json.dumps(payload), encoding="utf-8")
        return load_project(tmp_path)
    return make


# ---- zahtevi i oznake ------------------------------------------------------------------------

def test_happy_path_all_pass(make_project):
    p = make_project()
    for fn in (traceability.safety_class, traceability.requirements_documented,
               traceability.requirement_has_test, traceability.test_has_requirement,
               traceability.code_tagged, testing.tests_passing, testing.tests_records,
               testing.golden_tests, risk.risk_plan, risk.hazards_identified,
               risk.controls_defined, risk.controls_verified):
        outcome = fn(p)
        assert outcome.passed, (fn.__name__, outcome.details)


def test_safety_class_without_rationale_fails(make_project):
    p = make_project(config=CONFIG.replace("  safety_class_rationale: Greška može da povredi pacijenta.\n", ""))
    assert not traceability.safety_class(p).passed


def test_requirement_without_acceptance_criterion_fails(make_project):
    p = make_project(requirements=REQUIREMENTS.replace("Drugi kriterijum", ""))
    out = traceability.requirements_documented(p)
    assert not out.passed and "REQ-02" in out.details[0]


def test_duplicate_requirement_fails(make_project):
    p = make_project(requirements=REQUIREMENTS + "| REQ-01 | Opet | Opet |\n")
    assert not traceability.requirements_documented(p).passed


def test_requirement_without_test_fails(make_project):
    tests = _tests()
    del tests["t::test_b"]
    out = traceability.requirement_has_test(make_project(tests=tests))
    assert not out.passed and "REQ-02" in out.details[0]


def test_untagged_test_and_unknown_requirement_fail(make_project):
    tests = _tests(**{"t::test_c": {"reqs": [], "outcome": "passed"},
                      "t::test_d": {"reqs": ["REQ-99"], "outcome": "passed"}})
    out = traceability.test_has_requirement(make_project(tests=tests))
    assert not out.passed
    assert any("test_c" in d for d in out.details) and any("REQ-99" in d for d in out.details)


def test_code_tags_missing_and_unknown_fail(make_project):
    out = traceability.code_tagged(make_project(code="# REQ-01\n# REQ-77\n"))
    assert not out.passed
    assert any("REQ-02" in d for d in out.details) and any("REQ-77" in d for d in out.details)


# ---- testovi i zapisi ------------------------------------------------------------------------

def test_missing_results_is_an_error_not_a_pass(make_project):
    p = make_project(tests=False)
    with pytest.raises(EvidenceError):
        testing.tests_passing(p)
    profile = load_profile("iec62304")
    results = {r.control.check: r for r in evaluate(p, [profile]).results}
    assert results["tests.passing"].status is Status.ERROR


@pytest.mark.parametrize("outcome", ["failed", "skipped", "not-run", "error"])
def test_any_non_passing_test_fails(make_project, outcome):
    p = make_project(tests=_tests(**{"t::test_a": {"reqs": ["REQ-01"], "outcome": outcome}}))
    assert not testing.tests_passing(p).passed


def test_record_without_tester_fails(make_project):
    out = testing.tests_records(make_project(meta={"run_by": ""}))
    assert not out.passed and "run_by" in out.details[0]


def test_record_without_project_specific_field_fails(make_project):
    out = testing.tests_records(make_project(meta={"data_version": None}))
    assert not out.passed and "data_version" in out.details[0]


def test_skipped_golden_test_fails(make_project):
    p = make_project(tests=_tests(**{"t::test_golden": {"reqs": ["REQ-01"], "outcome": "skipped", "golden": True}}))
    assert not testing.golden_tests(p).passed


def test_no_golden_tests_fails(make_project):
    tests = _tests()
    del tests["t::test_golden"]
    assert not testing.golden_tests(make_project(tests=tests)).passed


# ---- rizik -----------------------------------------------------------------------------------

def test_high_risk_without_control_fails(make_project):
    p = make_project(risks=RISKS.replace("| 5 | 3 | REQ-01 | 1 |", "| 5 | 3 | | - |"))
    out = risk.controls_defined(p)
    assert not out.passed and "RISK-01" in out.details[0]


def test_residual_risk_above_threshold_fails(make_project):
    p = make_project(risks=RISKS.replace("| 5 | 3 | REQ-01 | 1 |", "| 5 | 3 | REQ-01 | 2 |"))
    assert not risk.controls_defined(p).passed


def test_control_referencing_unknown_requirement_fails(make_project):
    p = make_project(risks=RISKS.replace("| REQ-01 | 1 |", "| REQ-09 | 1 |"))
    assert not risk.controls_defined(p).passed


def test_invalid_severity_fails(make_project):
    p = make_project(risks=RISKS.replace("| 5 | 3 |", "| 7 | 3 |"))
    assert not risk.hazards_identified(p).passed


def test_control_with_failing_test_is_not_verified(make_project):
    p = make_project(tests=_tests(**{"t::test_a": {"reqs": ["REQ-01"], "outcome": "failed"}}))
    out = risk.controls_verified(p)
    assert not out.passed and "REQ-01" in out.details[0]


def test_missing_plan_section_fails(make_project):
    p = make_project(risks=RISKS.replace("## Plan upravljanja rizikom", "## Nešto drugo"))
    assert not risk.risk_plan(p).passed


def test_matrix_links_requirement_code_tests_and_risks(make_project):
    rows = {r.requirement.id: r for r in build_matrix(make_project())}
    assert rows["REQ-01"].code == ["src/app.py:1"]
    assert set(rows["REQ-01"].tests) == {"t::test_a", "t::test_golden"}
    assert rows["REQ-01"].risks == ["RISK-01"] and rows["REQ-01"].verified


# ---- git: commitovi i poreklo AI koda -------------------------------------------------------------

def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=Tester", "-c", "user.email=t@example.invalid",
                    *args], check=True, capture_output=True)


def _commit(root, message, name="f.txt"):
    (root / name).write_text(message, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


@pytest.fixture()
def repo_project(make_project, tmp_path):
    _git(tmp_path, "init", "-q")
    p = make_project()
    _commit(tmp_path, "Initial import without references")
    return p


def test_commit_without_reference_fails(repo_project):
    out = traceability.commit_references(repo_project)
    assert not out.passed and any("Initial import" in d for d in out.details)


def test_commits_since_baseline_with_references_pass(repo_project, tmp_path):
    base = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    cfg = tmp_path / "compliance.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + f"  traceability_since: '{base}'\n", encoding="utf-8")
    _commit(tmp_path, "Fix pair order (REQ-01)\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>", "a.txt")
    _commit(tmp_path, "Update risk table RISK-01\n\nAI-Assisted: no", "b.txt")
    p = load_project(tmp_path)
    assert traceability.commit_references(p).passed
    out = traceability.ai_provenance(p)
    assert out.passed and "1 commitova uz AI, 1 bez AI" in out.details[0]


def test_commit_without_provenance_declaration_fails(repo_project, tmp_path):
    _commit(tmp_path, "Add feature REQ-02", "c.txt")
    out = traceability.ai_provenance(load_project(tmp_path))
    assert not out.passed and any("Add feature" in d for d in out.details)


def test_unknown_baseline_is_an_error(repo_project, tmp_path):
    cfg = tmp_path / "compliance.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "  traceability_since: 'deadbeef'\n", encoding="utf-8")
    with pytest.raises(EvidenceError):
        traceability.commit_references(load_project(tmp_path))


def test_stale_results_fail(repo_project, tmp_path):
    """Rezultati za drugi commit ne dokazuju trenutni kod."""
    out = testing.tests_passing(repo_project)  # META.commit je abc1234, a HEAD je drugi
    assert not out.passed and any("ponovo pokreni" in d for d in out.details)


def test_project_rules_found_up_to_repo_root(repo_project, tmp_path):
    assert not traceability.ai_project_rules(repo_project).passed
    (tmp_path / "CLAUDE.md").write_text("pravila", encoding="utf-8")
    assert traceability.ai_project_rules(repo_project).passed


def test_merge_commits_are_not_checked(repo_project, tmp_path):
    """Merge commit ne donosi nov kod; proveravaju se commitovi koje spaja."""
    base = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    cfg = tmp_path / "compliance.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + f"  traceability_since: '{base}'\n", encoding="utf-8")
    _commit(tmp_path, "Set baseline REQ-01\n\nAI-Assisted: no", "z.txt")
    _git(tmp_path, "checkout", "-q", "-b", "side")
    _commit(tmp_path, "Side work REQ-02\n\nAI-Assisted: no", "s.txt")
    _git(tmp_path, "checkout", "-q", "-")
    _commit(tmp_path, "Main work REQ-01\n\nAI-Assisted: no", "m.txt")
    _git(tmp_path, "merge", "-q", "--no-ff", "side", "-m", "Merge branch 'side'")
    p = load_project(tmp_path)
    assert traceability.commit_references(p).passed
    assert traceability.ai_provenance(p).passed
    _commit(tmp_path, "No reference here", "n.txt")
    assert not traceability.commit_references(load_project(tmp_path)).passed
