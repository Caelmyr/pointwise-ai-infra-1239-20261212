"""Acceptance coverage contracts: structured check results."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AcceptanceCheck:
    """One acceptance invariant and its evaluation outcome."""

    check: str
    ok: bool
    detail: dict

    def to_dict(self) -> dict:
        return {"check": self.check, "ok": self.ok, "detail": self.detail}
