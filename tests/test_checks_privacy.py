"""Testovi provera zaštite podataka i tajni (security.*, privacy.*).

Svi „lični podaci“ i „tajne“ su izmišljeni i sklapaju se tek pri izvršavanju (konkatenacijom),
tako da ni ovaj fajl ne sadrži nešto što bi pre-commit hook ili provera repoa prijavili.
Poslednji test to i proverava.
"""
from pathlib import Path
from textwrap import dedent

import pytest

from medcomply.checks import privacy, security
from medcomply.engine import evaluate
from medcomply.models import Status
from medcomply.profiles import load_profile
from medcomply.project import load_project

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "bezbedan-recept"


# ---- izmišljeni podaci (sklapaju se u runtime-u) ----------------------------------------------

def make_jmbg(first12: str) -> str:
    """Izmišljen JMBG sa ispravnom kontrolnom cifrom."""
    d = [int(c) for c in first12]
    m = 11 - (7 * (d[0] + d[6]) + 6 * (d[1] + d[7]) + 5 * (d[2] + d[8])
              + 4 * (d[3] + d[9]) + 3 * (d[4] + d[10]) + 2 * (d[5] + d[11])) % 11
    return first12 + str(0 if m > 9 else m)


JMBG = make_jmbg("010199071" + "000")
EMAIL = "petar.petrovic" + "@" + "gmail.com"
PHONE = "+381 " + "64 123 4567"
LBO = "".join(str(i % 10) for i in range(1, 12))  # 11 cifara
SSN = "123" + "-45-" + "6789"
ANTHROPIC_KEY = "sk-" + "ant-" + "api03-" + "A" * 40
AWS_KEY = "AK" + "IA" + "Q" * 16
PASSWORD_VALUE = "S3cr" + "etVrednost99"
PRIVATE_KEY_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"


def make_project(tmp_path: Path, files: dict[str, str] | None = None, privacy_settings: str = "",
                 gitignore: str | None = None) -> object:
    privacy_block = ""
    if privacy_settings:
        privacy_block = "settings:\n  privacy:\n" + "".join(
            f"    {line}\n" for line in dedent(privacy_settings).splitlines())
    (tmp_path / "compliance.yaml").write_text(dedent("""\
        project: {name: T, safety_class: C, intended_use: test}
        profiles: [gdpr]
        paths: {source: src, tests: tests}
        """) + privacy_block, encoding="utf-8")
    if gitignore is not None:
        (tmp_path / ".gitignore").write_text(gitignore, encoding="utf-8")
    for rel, content in (files or {}).items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(content), encoding="utf-8")
    return load_project(tmp_path)


def text_of(outcome) -> str:
    return "\n".join(outcome.details + outcome.evidence)


# ---- prepoznavanje ličnih podataka -------------------------------------------------------------

def test_jmbg_validation():
    assert privacy.valid_jmbg(JMBG)
    wrong_check = JMBG[:-1] + str((int(JMBG[-1]) + 1) % 10)
    assert not privacy.valid_jmbg(wrong_check)
    assert not privacy.valid_jmbg(make_jmbg("320199071" + "000"))  # 32. dan ne postoji
    assert not privacy.valid_jmbg("12345")


@pytest.mark.parametrize("line, kind", [
    (f"pacijent,{JMBG}", "JMBG"),
    (f"kontakt: {EMAIL}", "e-mail adresa"),
    (f"tel {PHONE}", "broj telefona"),
    ("mob 06" + "4/123-4567", "broj telefona"),
    (f"LBO: {LBO}", "LBO / broj zdravstvenog osiguranja"),
    (f"ssn={SSN}", "SSN (HIPAA identifikator)"),
])
def test_find_personal_data(line, kind):
    assert privacy.find_personal_data("prvi red\n" + line) == [(2, kind)]


@pytest.mark.parametrize("line", [
    "DDInter1263,Naltrexone,DDInter1,Abacavir,Moderate",   # podaci iz baze znanja
    "lekar" + "@" + "example.com",                          # rezervisan domen za primere
    "git" + "@" + "github.com:org/repo.git",                # git adresa, ne osoba
    "Co-Authored-By: Claude <noreply" + "@" + "anthropic.com>",  # sistemska adresa u trailer-u
    "ikonica" + "@" + "2x.png",
    f"broj bez konteksta {LBO}",                            # 11 cifara bez oznake LBO
    "verzija 0.0641234567",
    f"{JMBG} medcomply: ignore",                            # svesno izuzet red (broji se)
])
def test_no_false_positives(line):
    assert privacy.find_personal_data(line) == []


def test_allowed_email_domain_from_settings():
    text = "dr" + "@" + "klinika-primer.rs"
    assert privacy.find_personal_data(text)
    assert privacy.find_personal_data(text, {"klinika-primer.rs"}) == []


def test_guard_rail_blocks_text_with_personal_data():
    privacy.assert_no_personal_data("def f(): return 1")
    with pytest.raises(privacy.PersonalDataError) as e:
        privacy.assert_no_personal_data(f"pacijent {JMBG}", what="diff")
    assert JMBG not in str(e.value), "poruka ne sme da ponovi lični podatak"


def test_pii_columns():
    assert privacy.pii_columns("ime;Prezime;JMBG;lek\n") == ["Prezime", "JMBG"]
    assert privacy.pii_columns("# komentar\nfirst_name,Date of birth,drug\n") == ["first_name", "Date of birth"]
    assert privacy.pii_columns("alias,generic_name\nBrufen,Ibuprofen\n") == []


# ---- privacy.no_personal_data_in_repo ---------------------------------------------------------

def test_repo_without_personal_data_passes(tmp_path):
    p = make_project(tmp_path, {"data/lekovi.csv": "alias,generic_name\nBrufen,Ibuprofen\n",
                                "src/app.py": "x = 1\n"})
    out = privacy.no_personal_data_in_repo(p)
    assert out.passed, out.details


def test_patient_csv_in_repo_fails_without_leaking_values(tmp_path):
    csv = f"ime,prezime,jmbg,telefon\nPetar,Petrović,{JMBG},{PHONE}\n"
    p = make_project(tmp_path, {"tests/data/pacijenti.csv": csv})
    out = privacy.no_personal_data_in_repo(p)
    assert not out.passed
    report = text_of(out)
    assert "tests/data/pacijenti.csv: tabela sa kolonama ličnih podataka (prezime, jmbg, telefon)" in report
    assert "tests/data/pacijenti.csv:2: JMBG" in report
    assert JMBG not in report and PHONE not in report


def test_ignore_marker_is_reported(tmp_path):
    p = make_project(tmp_path, {"docs/format.md": f"Primer formata: {JMBG}  <!-- medcomply: ignore -->\n"})
    out = privacy.no_personal_data_in_repo(p)
    assert out.passed
    assert any("izuzetih" in d for d in out.details)


def test_exclude_setting(tmp_path):
    p = make_project(tmp_path, {"vendor/x.txt": EMAIL}, privacy_settings='exclude: ["vendor/*"]\n')
    assert privacy.no_personal_data_in_repo(p).passed


# ---- security.no_secrets ----------------------------------------------------------------------

@pytest.mark.parametrize("line, kind", [
    (f'ANTHROPIC_API_KEY = "{ANTHROPIC_KEY}"', "Anthropic API ključ"),
    (f"aws_key: {AWS_KEY}", "AWS pristupni ključ"),
    (PRIVATE_KEY_HEADER, "privatni ključ"),
    (f'password = "{PASSWORD_VALUE}"', "vrednost za 'password' u kodu"),
    ("DATABASE_URL = 'postgresql://app:" + PASSWORD_VALUE + "@db.local:5432/x'", "connection string sa lozinkom"),
])
def test_find_secrets(line, kind):
    assert security.find_secrets(line) == [(1, kind)]


@pytest.mark.parametrize("line", [
    'password = os.environ["DB_PASSWORD"]',
    'api_key = "${ANTHROPIC_API_KEY}"',
    'password = "changeme"',
    "url = 'postgresql://app:<lozinka>@localhost/x'",
    "sk-ant-kratko",
])
def test_secret_placeholders_are_not_findings(line):
    assert security.find_secrets(line) == []


def test_secret_in_code_fails_without_leaking_value(tmp_path):
    p = make_project(tmp_path, {"src/config.py": f'KEY = "{ANTHROPIC_KEY}"\n'})
    out = security.no_secrets(p)
    assert not out.passed
    report = text_of(out)
    assert "src/config.py:1: Anthropic API ključ" in report
    assert ANTHROPIC_KEY not in report


def test_secret_files_fail_by_name(tmp_path):
    p = make_project(tmp_path, {".env": "X=1\n", ".env.example": "X=\n", "certs/server.pem": "x\n"})
    out = security.no_secrets(p)
    assert not out.passed
    report = text_of(out)
    assert ".env: fajl sa tajnama" in report and "certs/server.pem" in report
    assert ".env.example" not in report


def test_clean_project_has_no_secrets(tmp_path):
    p = make_project(tmp_path, {"src/app.py": 'TOKEN = os.environ.get("TOKEN")\n'})
    out = security.no_secrets(p)
    assert out.passed, out.details


# ---- security.gitignore -----------------------------------------------------------------------

FULL_GITIGNORE = dedent("""\
    .venv/
    build/
    .env*
    !.env.example
    *.pem
    *.key
    credentials*
    *.db
    *.sqlite
    *.log
    logs/
    exports/
    patient_data/
    """)


def test_gitignore_complete_passes(tmp_path):
    out = security.gitignore(make_project(tmp_path, gitignore=FULL_GITIGNORE))
    assert out.passed, out.details


def test_gitignore_missing_entries_fails(tmp_path):
    out = security.gitignore(make_project(tmp_path, gitignore="build/\n.venv/\n"))
    assert not out.passed
    assert ".env*" in out.details[0] and "patient_data/" in out.details[0]


def test_gitignore_negation_reincludes(tmp_path):
    out = security.gitignore(make_project(tmp_path, gitignore=FULL_GITIGNORE + "!*.db\n"))
    assert not out.passed and "*.db" in out.details[0]


def test_no_gitignore_fails(tmp_path):
    (tmp_path / ".git").mkdir()  # granica repoa: ne gledaj .gitignore iznad tmp_path
    assert not security.gitignore(make_project(tmp_path)).passed


def test_gitignore_extra_entries_from_settings(tmp_path):
    p = make_project(tmp_path, gitignore=FULL_GITIGNORE, privacy_settings='gitignore_required: ["*.xlsx"]\n')
    out = security.gitignore(p)
    assert not out.passed and "*.xlsx" in out.details[0]


@pytest.mark.parametrize("rule, path, ignored", [
    ("build/", "build/x.txt", True),
    ("build/", "build", False),          # pravilo za folder ne važi za fajl istog imena
    ("*.log", "a/b/app.log", True),
    ("/logs/", "logs/x", True),
    ("/logs/", "src/logs/x", False),     # usidreno pravilo
    ("data/*.db", "data/p.db", True),
])
def test_gitignore_rule_matching(rule, path, ignored):
    assert security.is_ignored(path, [("", rule)]) is ignored


def test_gitignore_rules_from_parent_apply_with_prefix():
    # pravilo iz korena repoa '/examples/x/secret.db' važi za projekat u examples/x
    assert security.is_ignored("secret.db", [("examples/x", "/examples/x/secret.db")])


# ---- privacy.no_personal_data_in_logs ---------------------------------------------------------

@pytest.mark.parametrize("code, bad", [
    ('import logging\nlog = logging.getLogger()\nlog.info(f"pacijent {patient.jmbg}")\n', True),
    ('logger.warning("Nije nađen %s", patient_name)\n', True),
    ('print(row["email"])\n', True),
    ('raise ValueError(f"Neispravan JMBG: {jmbg}")\n', True),
    ('logger.info("Provereno %d lekova", len(drugs))\n', False),
    ('logger.info("Pacijent %s", anonymize(patient))\n', False),   # sanitizer
    ('raise DataSourceError("baza nije dostupna")\n', False),
])
def test_logs_static_analysis(tmp_path, code, bad):
    p = make_project(tmp_path, {"src/app.py": code})
    out = privacy.no_personal_data_in_logs(p)
    assert out.passed is (not bad), out.details


def test_log_files_in_repo_fail(tmp_path):
    out = privacy.no_personal_data_in_logs(make_project(tmp_path, {"logs/app.txt": "x", "run.log": "x"}))
    assert not out.passed
    assert {"logs/app.txt: log fajl je u repou", "run.log: log fajl je u repou"} <= set(out.details)


def test_tests_are_excluded_from_code_analysis(tmp_path):
    p = make_project(tmp_path, {"tests/test_x.py": "print(patient_name)\n"})
    assert privacy.no_personal_data_in_logs(p).passed


def test_custom_sanitizer_from_settings(tmp_path):
    code = 'logger.info("%s", pseudonim(patient))\n'
    assert not privacy.no_personal_data_in_logs(make_project(tmp_path, {"src/a.py": code})).passed
    p = make_project(tmp_path, {"src/a.py": code}, privacy_settings='sanitizers: ["pseudonim"]\n')
    assert privacy.no_personal_data_in_logs(p).passed


# ---- privacy.no_personal_data_to_external_ai (guard rail) --------------------------------------

AI_CODE = """\
    import anthropic
    client = anthropic.Anthropic()

    def explain(patient, drugs):
        return client.messages.create(
            model="claude-opus-5-5", max_tokens=500,
            messages=[{"role": "user", "content": f"Pacijent {patient.full_name}, lekovi {drugs}"}])
    """


def test_personal_data_to_ai_is_blocked(tmp_path):
    out = privacy.no_personal_data_to_external_ai(make_project(tmp_path, {"src/ai.py": AI_CODE}))
    assert not out.passed
    assert "src/ai.py:5: client.messages.create(…) šalje full_name, patient → Anthropic API" in out.details


def test_ai_call_with_sanitized_data_passes(tmp_path):
    code = AI_CODE.replace("{patient.full_name}", "{deidentify(patient)}")
    out = privacy.no_personal_data_to_external_ai(make_project(tmp_path, {"src/ai.py": code}))
    assert out.passed, out.details


def test_ai_call_without_personal_data_passes(tmp_path):
    code = AI_CODE.replace("Pacijent {patient.full_name}, ", "")
    out = privacy.no_personal_data_to_external_ai(make_project(tmp_path, {"src/ai.py": code}))
    assert out.passed, out.details
    assert not any("od toga AI: 0" in d for d in out.details)


def test_http_post_with_personal_data_is_blocked(tmp_path):
    code = 'import requests\nrequests.post("https://api.nesto.com/x", json={"jmbg": p.id})\n'
    out = privacy.no_personal_data_to_external_ai(make_project(tmp_path, {"src/sync.py": code}))
    assert not out.passed
    assert "jmbg" in out.details[0] and "HTTP" in out.details[0]


# ---- privacy.external_services ----------------------------------------------------------------

SERVICES_CODE = """\
    import urllib.request
    import anthropic
    BASE = "https://api.lekovi-primer.rs/v1"
    LOCAL = "http://localhost:8000"
    """


def test_undeclared_external_services_fail(tmp_path):
    out = privacy.external_services(make_project(tmp_path, {"src/s.py": SERVICES_CODE}))
    assert not out.passed
    report = text_of(out)
    assert "anthropic (u src/s.py) nije na spisku obrađivača" in report
    assert "api.lekovi-primer.rs" in report
    assert "localhost" not in report


def test_declared_external_services_pass_with_evidence(tmp_path):
    settings = dedent("""\
        external_services:
          - {name: Anthropic, match: [anthropic], location: SAD, personal_data: false}
          - {name: Registar lekova, match: [lekovi-primer.rs], location: Srbija}
          - {name: Nekorišćen, match: [nesto.eu], location: EU}
        """)
    p = make_project(tmp_path, {"src/s.py": SERVICES_CODE}, privacy_settings=settings)
    out = privacy.external_services(p)
    assert out.passed, out.details
    assert "Anthropic [SAD]: anthropic" in out.evidence
    assert any("Nekorišćen" in d for d in out.details)


def test_invalid_service_declaration_is_error_not_pass(tmp_path):
    p = make_project(tmp_path, {"src/s.py": SERVICES_CODE},
                     privacy_settings="external_services:\n  - {name: X}\n")
    profile = load_profile("gdpr")
    control = next(c for c in profile.controls if c.check == "privacy.external_services")
    profile = type(profile)(id=profile.id, name=profile.name, source=profile.source, scope=profile.scope,
                            controls=(control,))
    r = evaluate(p, [profile]).results[0]
    assert r.status is Status.ERROR


def test_no_external_services(tmp_path):
    out = privacy.external_services(make_project(tmp_path, {"src/a.py": "x = 1\n"}))
    assert out.passed and "Kod ne poziva spoljne servise" in out.details


# ---- primer aplikacije i ovaj fajl ------------------------------------------------------------

def test_example_project_passes_data_protection_checks():
    p = load_project(EXAMPLE)
    for fn in (security.no_secrets, security.gitignore, privacy.no_personal_data_in_repo,
               privacy.no_personal_data_in_logs, privacy.no_personal_data_to_external_ai,
               privacy.external_services):
        out = fn(p)
        assert out.passed, (fn.__name__, out.details)


def test_this_test_file_contains_no_real_looking_data():
    """Izmišljeni podaci se sklapaju u runtime-u, pa pre-commit hook ne prijavljuje ovaj fajl."""
    text = Path(__file__).read_text(encoding="utf-8")
    assert security.find_secrets(text) == []
    assert privacy.find_personal_data(text) == []


# ---- pre-commit hook --------------------------------------------------------------------------

def test_hook_scan_blocks_patient_data_and_secrets():
    from medcomply.hooks import scan
    files = {
        "examples/app/data/pacijenti.csv": f"ime,prezime,jmbg\nPetar,Petrović,{JMBG}\n".encode(),
        "src/config.py": f'KEY = "{AWS_KEY}"\n'.encode(),
        ".env": b"X=1\n",
        "src/ok.py": b"x = 1\n",
        "logo.png": b"\x89PNG\0\0" + JMBG.encode(),
    }
    findings = scan(list(files), files.__getitem__)
    joined = "\n".join(findings)
    assert "examples/app/data/pacijenti.csv: tabela sa kolonama ličnih podataka (prezime, jmbg)" in joined
    assert "examples/app/data/pacijenti.csv:2: JMBG (GDPR čl. 9)" in joined
    assert "src/config.py:1: AWS pristupni ključ (GDPR čl. 32)" in joined
    assert ".env: fajl sa tajnama" in joined
    assert "src/ok.py" not in joined and "logo.png" not in joined
    assert JMBG not in joined and AWS_KEY not in joined
