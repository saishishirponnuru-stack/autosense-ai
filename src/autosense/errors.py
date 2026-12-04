"""Public failure descriptions are constants; SDK exception text is never echoed."""

from .contracts import AssessmentError


class AutoSenseError(Exception):
    code = "INTERNAL"
    message = "Unexpected error. Use the error ID for diagnosis."
    exit_code = 1
    retryable = False

    def __init__(self) -> None:
        super().__init__(self.message)
        self.detail: AssessmentError | None = None
        self.retry_after: float | None = None


class InputError(AutoSenseError):
    code, message, exit_code = (
        "INPUT",
        "Select a supported scenario, scope and compatible controls.",
        2,
    )


class ConfigError(AutoSenseError):
    code, message, exit_code = (
        "CONFIG",
        "Invalid AutoSense configuration. Check documented settings.",
        2,
    )


class MissingCredential(ConfigError):
    message = "Live mode requires GOOGLE_API_KEY or GEMINI_API_KEY in the current process."


class ProviderError(AutoSenseError):
    exit_code = 3


class ProviderAuth(ProviderError):
    code, message = "PROVIDER_AUTH", "Gemini rejected the configured credential."


class ProviderQuota(ProviderError):
    code, message = "PROVIDER_QUOTA", "Gemini quota unavailable. Check the project allowance."


class ProviderRate(ProviderError):
    code, message, retryable = "PROVIDER_RATE", "Gemini is temporarily throttling requests.", True


class ProviderTimeout(ProviderError):
    code, message, retryable = (
        "PROVIDER_TIMEOUT",
        "Gemini did not finish within the deadline.",
        True,
    )


class ProviderUnavailable(ProviderError):
    code, message, retryable = "PROVIDER_UNAVAILABLE", "Gemini is temporarily unavailable.", True


class ProviderModel(ProviderError):
    code, message = "PROVIDER_MODEL", "The configured model or generation method is unavailable."


class ProviderSchema(ProviderError):
    code = "PROVIDER_SCHEMA"
    message = "Gemini rejected the response schema: HTTP 400 INVALID_ARGUMENT, too many constraint states."


class ProviderRefused(ProviderError):
    code, message = "PROVIDER_REFUSED", "Gemini did not supply an admissible assessment."


class ValidationFailure(AutoSenseError):
    exit_code = 4


class PolicyError(ValidationFailure):
    code, message = "POLICY", "Policy inputs or version are inconsistent. No decision issued."


class SchemaError(ValidationFailure):
    code, message = "SCHEMA", "Incomplete or invalid structured response; no decision issued."


class SemanticError(ValidationFailure):
    code, message = "SEMANTIC", "The analysis failed local content checks; no decision issued."

    def __init__(self, rule: str | None = None) -> None:
        if rule in {
            "hazard_coverage",
            "duplicate_control",
            "gap_exclusivity",
            "incompatible_control",
            "missing_effective_control",
            "duplicate_evidence",
            "unknown_evidence",
            "authority_boundary",
            "duplicate_claim",
            "activity_description",
            "duplicate_activity",
            "quantum_axis_coverage",
            "quantum_tier_maturity",
            "quantum_unsubstantiated_benchmark",
            "quantum_workload_feasibility",
            "quantum_pair_maturity",
            "quantum_pair_evidence",
            "quantum_duplicate_statement",
        }:
            self.message = f"Local validation failed: {rule}; no decision issued."
        super().__init__()
