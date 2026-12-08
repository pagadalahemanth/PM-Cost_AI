"""Exceptions raised when costing inputs violate domain rules."""


class DomainError(Exception):
    """Base exception for invalid business inputs."""


class InvalidRecipeError(DomainError):
    """Raised when a recipe cannot be used for a calculation."""


class InvalidCostStructureError(DomainError):
    """Raised when a cost structure is incomplete or inconsistent."""


class PriceResolutionError(DomainError):
    """Raised when exactly one effective material price cannot be resolved."""


class InvalidQuoteReviewError(DomainError):
    """Raised when a quote review or price commit violates workflow rules."""


class InvalidMappingError(DomainError):
    """Raised when a mapping is missing, inactive, or not effective."""
