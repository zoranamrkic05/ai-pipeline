"""Registar provera. Svaka provera se registruje pod ID-jem koji koristi profil (polje 'check').

    @register("security.no_secrets")
    def no_secrets(project: Project) -> CheckOutcome: ...
"""
from __future__ import annotations

from typing import Callable

from .models import CheckOutcome

CheckFn = Callable[["object"], CheckOutcome]

_CHECKS: dict[str, CheckFn] = {}


def register(check_id: str) -> Callable[[CheckFn], CheckFn]:
    def deco(fn: CheckFn) -> CheckFn:
        if check_id in _CHECKS:
            raise ValueError(f"Provera '{check_id}' je već registrovana")
        _CHECKS[check_id] = fn
        return fn
    return deco


def get_check(check_id: str) -> CheckFn | None:
    return _CHECKS.get(check_id)


def registered_checks() -> dict[str, CheckFn]:
    return dict(_CHECKS)


def load_builtin_checks() -> None:
    """Uvozi sve module iz medcomply.checks da bi se provere registrovale."""
    import importlib
    import pkgutil

    from . import checks

    for mod in pkgutil.iter_modules(checks.__path__):
        importlib.import_module(f"{checks.__name__}.{mod.name}")
