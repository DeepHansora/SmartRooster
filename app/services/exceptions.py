"""Domain exceptions for the service layer."""


class DomainError(Exception):
    """Base class for business/domain errors."""


class NotFoundError(DomainError):
    """Raised when a referenced entity does not exist."""


class ConflictError(DomainError):
    """Raised on duplicate records or invalid state transitions."""


class BusinessRuleError(DomainError):
    """Raised when a domain invariant or staffing rule is violated."""
