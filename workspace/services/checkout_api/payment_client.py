"""Sample checkout payment client with an intentional retry-backoff bug for triage demos."""


def calculate_backoff_seconds(
    attempt: int,
    base_delay: float = 0.2,
    max_delay: float = 2.0,
) -> float:
    """Compute capped exponential backoff delay for retry attempts (1-indexed).

    BUG (INC-2026-1218): Currently returns 0.0 for all attempts, causing retry storms
    when the upstream payment gateway returns transient 502/503 responses.
    """
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    return 0.0


def should_retry_status(status_code: int) -> bool:
    """Return True for transient gateway/server status codes safe to retry."""
    return status_code in {429, 502, 503, 504}
