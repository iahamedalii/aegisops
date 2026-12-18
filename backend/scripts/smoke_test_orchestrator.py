"""Live Phase 4 smoke test against running backend + Ollama + MCP servers + Postgres."""

import argparse
import json
import uuid

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description="Live smoke test for AegisOps Orchestrator.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument(
        "--prompt",
        default=(
            "Investigate why checkout-api is returning HTTP 502 errors: check our internal "
            "runbooks/postmortems and checkout-api error logs, then summarize the root cause "
            "with exact citations."
        ),
    )
    args = parser.parse_args()

    thread_id = f"smoke-{uuid.uuid4().hex[:8]}"
    print(f"Sending incident triage prompt (thread_id={thread_id})...")
    with httpx.Client(base_url=args.base_url, timeout=180.0) as client:
        resp = client.post(
            "/api/v1/orchestrator/run",
            json={"thread_id": thread_id, "message": args.prompt},
        )
        resp.raise_for_status()
        data = resp.json()

    print(f"Status: {data['status']} | Steps: {data['step_count']}")
    print(f"Citations retrieved: {len(data['retrieved_docs'])}")
    for doc in data["retrieved_docs"][:3]:
        print(f"  - {doc.get('filename')} :: {doc.get('section_header')}")

    print("\nAgent trace:")
    for ev in data["agent_trace"]:
        print(
            f"  step={ev['step']} [{ev['agent']}] {ev['action']} "
            f"({ev['status']}, {ev['duration_ms']}ms): {ev['detail']}"
        )

    if data["status"] == "interrupted" and data.get("pending_approval"):
        print("\nPaused on HITL approval:")
        print(json.dumps(data["pending_approval"], indent=2))
    else:
        print("\nFinal response:\n" + data["final_response"])


if __name__ == "__main__":
    main()
