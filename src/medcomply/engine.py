"""Engine: za svaku kontrolu iz izabranih profila određuje status.

Pravila (vidi docs/PLAN.md §3):
- kontrola van klase bezbednosti projekta → NOT_APPLICABLE;
- attestation → ATTESTED ako postoji potvrda, inače NEEDS_ATTESTATION;
- automated/evidence bez implementirane provere → NOT_VERIFIED (nikad PASS);
- provera koja baci izuzetak → ERROR (nikad PASS); NotVerified → NOT_VERIFIED sa razlogom;
- evidence: i kada artefakt postoji, sadržaj potvrđuje čovek → bez potvrde NEEDS_ATTESTATION.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .models import ControlResult, NotVerified, OK_STATUSES, Profile, Status, Verification
from .profiles import load_profile
from .project import Project
from .registry import CheckFn, get_check, load_builtin_checks


@dataclass
class Report:
    project: Project
    profiles: list[Profile]
    results: list[ControlResult]

    @property
    def blocking(self) -> list[ControlResult]:
        return [r for r in self.results if r.blocking]

    @property
    def open_items(self) -> list[ControlResult]:
        return [r for r in self.results if r.status not in OK_STATUSES]

    def counts(self) -> dict[str, int]:
        out = {s.value: 0 for s in Status}
        for r in self.results:
            out[r.status.value] += 1
        return out


def evaluate(project: Project, profiles: list[Profile] | None = None,
             lookup: Callable[[str], CheckFn | None] = get_check) -> Report:
    if profiles is None:
        load_builtin_checks()
        profiles = [load_profile(p) for p in project.profiles]
    results: list[ControlResult] = []
    for profile in profiles:
        for control in profile.controls:
            results.append(_evaluate_control(project, control, lookup))
    return Report(project=project, profiles=profiles, results=results)


def _evaluate_control(project, control, lookup) -> ControlResult:
    if project.safety_class not in control.safety_classes:
        return ControlResult(control, Status.NOT_APPLICABLE,
                             [f"Ne važi za klasu {project.safety_class} (važi za {', '.join(control.safety_classes)})"])

    attestation = project.attestations.get(control.id)

    if control.verification is Verification.ATTESTATION:
        if attestation:
            return ControlResult(control, Status.ATTESTED, attestation=attestation)
        return ControlResult(control, Status.NEEDS_ATTESTATION,
                             ["Organizaciona/pravna obaveza: potrebna potvrda odgovorne osobe"])

    fn = lookup(control.check)
    if fn is None:
        return ControlResult(control, Status.NOT_VERIFIED,
                             [f"Provera '{control.check}' još nije implementirana"])
    try:
        outcome = fn(project)
    except NotVerified as e:
        return ControlResult(control, Status.NOT_VERIFIED, [str(e)])
    except Exception as e:  # noqa: BLE001 – greška se prijavljuje kao ERROR, ne guta se
        return ControlResult(control, Status.ERROR, [f"{type(e).__name__}: {e}"])

    if not outcome.passed:
        return ControlResult(control, Status.FAIL, outcome.details, outcome.evidence)
    if control.verification is Verification.EVIDENCE:
        if attestation:
            return ControlResult(control, Status.ATTESTED, outcome.details, outcome.evidence, attestation)
        return ControlResult(control, Status.NEEDS_ATTESTATION,
                             outcome.details + ["Artefakt postoji; sadržaj treba da potvrdi odgovorna osoba"],
                             outcome.evidence)
    return ControlResult(control, Status.PASS, outcome.details, outcome.evidence)
