"""Zajednički alati za provere koje čitaju fajlove projekta (security, privacy).

Spisak fajlova: ako je projekat u git repou, to su fajlovi koje git prati plus novi fajlovi koji
nisu ignorisani (`git ls-files --cached --others --exclude-standard`) – tačno ono što može da uđe
u commit. Van git-a: svi fajlovi osim uobičajenih generisanih foldera. Izvor se navodi u detaljima
izveštaja, da revizor zna šta je pregledano.
"""
from __future__ import annotations

import bisect
import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

# Folderi koji se ne pregledaju van git-a (generisani ili okruženja); u git-u odlučuje .gitignore.
SKIP_DIRS = {".git", ".venv", "venv", "env", "build", "dist", "__pycache__", "node_modules",
             ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox"}

# Red sa ovom oznakom se ne prijavljuje (npr. dokumentacija formata). Broj takvih redova se
# uvek navodi u izveštaju, da izuzetak ne bude skriven.
IGNORE_MARKER = "medcomply: ignore"


@dataclass(frozen=True)
class FileList:
    root: Path
    files: list[str]  # relativne putanje sa '/'
    source: str       # odakle je spisak ("git" ili "fajl sistem")


def privacy_settings(project) -> dict:
    s = (project.settings or {}).get("privacy") or {}
    if not isinstance(s, dict):
        raise ValueError("compliance.yaml: 'settings.privacy' mora biti mapa")
    return s


def list_project_files(project) -> FileList:
    root = Path(project.root)
    git = _git_files(root)
    if git is not None:
        files = [f for f in git if (root / f).is_file()]
        source = "git (praćeni + novi neignorisani fajlovi)"
    else:
        files = _walk(root)
        source = "fajl sistem"
    exclude = privacy_settings(project).get("exclude") or []
    files = sorted(f for f in files if not any(fnmatch.fnmatch(f, pat) for pat in exclude))
    return FileList(root=root, files=files, source=source)


def _git_files(root: Path) -> list[str] | None:
    """None ako projekat nije u git repou ili git nije dostupan (tada se čita fajl sistem)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "."],
            capture_output=True, check=True, timeout=60,
        ).stdout
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def _walk(root: Path) -> list[str]:
    result = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.endswith(".egg-info")]
        for name in filenames:
            result.append(Path(dirpath, name).relative_to(root).as_posix())
    return result


def read_text(path: Path) -> str | None:
    """Tekst fajla ili None za binarne fajlove (NUL bajt u prvih 8 KB)."""
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def python_files(project, files: FileList) -> list[str]:
    """Python fajlovi projekta osim testova (testovi smeju da imaju izmišljene podatke u pozivima)."""
    tests = (project.paths or {}).get("tests")
    prefix = PurePosixPath(tests).as_posix().rstrip("/") + "/" if tests else None
    return [f for f in files.files if f.endswith(".py") and not (prefix and f.startswith(prefix))]


class LineIndex:
    """Brzo mapiranje pozicije u tekstu na broj reda (regex se pušta preko celog teksta, ne red po red)."""

    def __init__(self, text: str):
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer(r"\n", text)]

    def line_no(self, pos: int) -> int:
        return bisect.bisect_right(self.starts, pos)

    def line(self, no: int) -> str:
        start = self.starts[no - 1]
        end = self.starts[no] - 1 if no < len(self.starts) else len(self.text)
        return self.text[start:end]

    def ignored(self, no: int) -> bool:
        return IGNORE_MARKER in self.line(no)


def location(rel: str, line_no: int | None = None) -> str:
    return f"{rel}:{line_no}" if line_no else rel
