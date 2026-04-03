class AssayError(Exception):
    """Base exception for all Assay errors."""


class ConfigError(AssayError):
    """Validation failures in experiment configuration."""


class ProviderError(AssayError):
    """API call failures from LLM providers."""

    def __init__(self, message: str, *, provider: str, retryable: bool):
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class ContentError(AssayError):
    """Empty, refused, or unparseable LLM responses."""

    def __init__(self, message: str, *, artefact_id: str, failure_type: str):
        super().__init__(message)
        self.artefact_id = artefact_id
        self.failure_type = failure_type


class BudgetExceededError(AssayError):
    """Budget limit reached."""

    def __init__(self, message: str, *, spent: float, limit: float):
        super().__init__(message)
        self.spent = spent
        self.limit = limit


class StateError(AssayError):
    """State file corruption or invalid state transitions."""
