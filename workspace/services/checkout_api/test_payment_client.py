"""Unit tests for checkout_api payment_client retry logic."""

import pytest
from payment_client import calculate_backoff_seconds, should_retry_status


def test_exponential_backoff_scales_and_caps() -> None:
    assert calculate_backoff_seconds(1, base_delay=0.2, max_delay=2.0) == pytest.approx(0.2)
    assert calculate_backoff_seconds(2, base_delay=0.2, max_delay=2.0) == pytest.approx(0.4)
    assert calculate_backoff_seconds(3, base_delay=0.2, max_delay=2.0) == pytest.approx(0.8)
    assert calculate_backoff_seconds(5, base_delay=0.2, max_delay=2.0) == pytest.approx(2.0)


def test_backoff_rejects_non_positive_attempt() -> None:
    with pytest.raises(ValueError):
        calculate_backoff_seconds(0)


def test_retryable_status_codes() -> None:
    assert should_retry_status(502) is True
    assert should_retry_status(503) is True
    assert should_retry_status(400) is False
