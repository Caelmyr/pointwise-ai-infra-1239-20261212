"""FillGuard error hierarchy.

All domain failures derive from :class:`FillGuardError` so callers (CLI,
HTTP layer) can map them to stable status codes without catching broad
built-in exceptions.
"""


class FillGuardError(Exception):
    """Base class for every FillGuard domain error."""


class ValidationError(FillGuardError):
    """Input data failed domain validation (maps to HTTP 400)."""


class StateConflictError(FillGuardError):
    """Operation conflicts with persisted batch/voucher state (HTTP 409)."""


class IntegrityError(FillGuardError):
    """Hash chain, snapshot or voucher binding failed verification (HTTP 409)."""


class VoucherError(StateConflictError):
    """Voucher lifecycle rule violation (immutability / rebinding)."""
