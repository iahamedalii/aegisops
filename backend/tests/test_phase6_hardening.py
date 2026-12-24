"""Phase 6 hardening tests: sandbox dual-path bundling and untruncated file context."""

from app.orchestrator.nodes import (
    CodingFixProposal,
    _state_brief,
    build_sandbox_file_bundle,
)


def test_sandbox_file_bundle_supports_both_flat_and_nested_imports() -> None:
    proposal = CodingFixProposal(
        target_path="services/checkout_api/payment_client.py",
        module_filename="payment_client.py",
        test_filename="test_payment_client.py",
        original_snippet="return 0.0",
        replacement_snippet="return min(base_delay * (2 ** (attempt - 1)), max_delay)",
        full_fixed_module="def calculate_backoff_seconds(attempt: int) -> float:\n    return 0.2\n",
        unit_test_code=(
            "from services.checkout_api.payment_client import calculate_backoff_seconds\n"
            "def test_ok(): assert calculate_backoff_seconds(1) == 0.2\n"
        ),
        explanation="Fix backoff",
    )

    bundle = build_sandbox_file_bundle(proposal)
    assert "payment_client.py" in bundle
    assert "test_payment_client.py" in bundle
    assert "services/checkout_api/payment_client.py" in bundle
    assert "services/__init__.py" in bundle
    assert "services/checkout_api/__init__.py" in bundle


def test_state_brief_preserves_full_inspected_file_content() -> None:
    file_text = "\n".join(f"line_{i} = {i}" for i in range(40)) + "\n    return 0.0\n"
    state = {
        "step_count": 2,
        "ops_findings": [
            {
                "tool": "inspect_repo_file",
                "status": "executed",
                "result": {
                    "relative_path": "services/checkout_api/payment_client.py",
                    "content": file_text,
                },
            }
        ],
    }
    brief = _state_brief(state)  # type: ignore[arg-type]
    assert brief["ops_findings"][0]["relative_path"] == "services/checkout_api/payment_client.py"
    assert "return 0.0" in brief["ops_findings"][0]["file_content"]


def test_unified_diff_separates_lines_without_trailing_newlines() -> None:
    from app.orchestrator.nodes import _build_unified_diff

    diff = _build_unified_diff(
        "services/checkout_api/payment_client.py",
        "    return 0.0",
        "    delay = base_delay * (2 ** (attempt - 1))\n    return min(delay, max_delay)",
    )
    lines = diff.splitlines()
    assert "-    return 0.0" in lines
    assert "+    delay = base_delay * (2 ** (attempt - 1))" in lines
    assert "+    return min(delay, max_delay)" in lines


def test_ops_tool_decision_and_brief_support_search_code() -> None:
    from app.orchestrator.nodes import OpsToolDecision

    decision = OpsToolDecision(
        tool_name="search_code",
        arguments={"query": "calculate_backoff_seconds", "file_glob": "*.py"},
        reason="Locate backoff function across repo",
    )
    assert decision.tool_name == "search_code"

    state = {
        "step_count": 1,
        "ops_findings": [
            {
                "tool": "search_code",
                "status": "executed",
                "result": {
                    "query": "calculate_backoff_seconds",
                    "total_matches": 1,
                    "matches": [
                        {
                            "relative_path": "services/checkout_api/payment_client.py",
                            "line_number": 4,
                            "line_text": "def calculate_backoff_seconds(",
                        }
                    ],
                },
            }
        ],
    }
    brief = _state_brief(state)  # type: ignore[arg-type]
    assert brief["ops_findings"][0]["total_matches"] == 1
    assert (
        brief["ops_findings"][0]["matches"][0]["relative_path"]
        == "services/checkout_api/payment_client.py"
    )


async def test_sse_generator_emits_keepalive_without_cancelling_slow_stream() -> None:
    import asyncio

    from app.api.routes.orchestrator import _sse_generator

    async def slow_stream():
        yield {"event": "started", "thread_id": "t-keepalive"}
        await asyncio.sleep(0.08)
        yield {"event": "completed", "thread_id": "t-keepalive"}

    chunks = [
        chunk
        async for chunk in _sse_generator(slow_stream(), keepalive_seconds=0.03)
    ]
    assert any(chunk == ": keepalive\n\n" for chunk in chunks)
    assert any("event: started" in chunk for chunk in chunks)
    assert any("event: completed" in chunk for chunk in chunks)
