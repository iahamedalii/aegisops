"""Live Docker smoke test verifying Phase 3 sandbox safety, errors, timeout, and isolation."""

import asyncio
import sys

from aegis_sandbox.runner import DockerSandboxRunner


async def main_async() -> None:
    runner = DockerSandboxRunner()

    print("1) Valid Python code execution...")
    ok_res = await runner.run_python("print('sandbox-ok', 21 * 2)")
    assert ok_res.status == "passed" and "sandbox-ok 42" in ok_res.stdout, ok_res
    print(f"   PASS ({ok_res.duration_ms}ms): {ok_res.stdout.strip()}")

    print("2) Catching syntax/runtime error...")
    err_res = await runner.run_python("def broken(:\n    pass")
    assert err_res.status == "failed" and "SyntaxError" in err_res.stderr, err_res
    print(f"   PASS ({err_res.duration_ms}ms): exit_code={err_res.exit_code} (SyntaxError caught)")

    print("3) Killing infinite loop on strict timeout (2s)...")
    loop_res = await runner.run_python("while True:\n    pass", timeout_seconds=2)
    assert loop_res.status == "timeout" and loop_res.timed_out is True, loop_res
    msg = loop_res.stderr.splitlines()[-1]
    print(f"   PASS ({loop_res.duration_ms}ms): killed cleanly ({msg})")

    print("4) Verifying network isolation & read-only rootfs...")
    iso_code = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('1.1.1.1', 80), timeout=1)\n"
        "    raise AssertionError('Network should be disabled!')\n"
        "except OSError:\n"
        "    print('network-blocked-ok')\n"
        "try:\n"
        "    open('/etc/aegis_escape_test', 'w').write('nope')\n"
        "    raise AssertionError('Rootfs should be read-only!')\n"
        "except OSError:\n"
        "    print('readonly-rootfs-ok')\n"
    )
    iso_res = await runner.run_python(iso_code, timeout_seconds=5)
    assert iso_res.status == "passed", iso_res
    assert "network-blocked-ok" in iso_res.stdout and "readonly-rootfs-ok" in iso_res.stdout
    print(f"   PASS ({iso_res.duration_ms}ms): network disabled + read-only rootfs verified")

    print("5) Running pytest inside sandbox...")
    pytest_res = await runner.run_pytest(
        files={
            "payment_client.py": (
                "def calculate_backoff_seconds(attempt: int, base_delay: float = 0.2, "
                "max_delay: float = 2.0) -> float:\n"
                "    return min(base_delay * (2 ** (attempt - 1)), max_delay)\n"
            ),
            "test_payment_client.py": (
                "from payment_client import calculate_backoff_seconds\n"
                "def test_backoff():\n"
                "    assert calculate_backoff_seconds(1) == 0.2\n"
                "    assert calculate_backoff_seconds(5) == 2.0\n"
            ),
        },
        timeout_seconds=10,
    )
    assert pytest_res.status == "passed" and "1 passed" in pytest_res.stdout, pytest_res
    print(f"   PASS ({pytest_res.duration_ms}ms): {pytest_res.stdout.strip().splitlines()[-1]}")

    print("6) Running offline FastAPI + SQLAlchemy + fakeredis pytest inside sandbox...")
    backend_libs_res = await runner.run_pytest(
        files={
            "test_backend_stack.py": (
                "import fakeredis\n"
                "from fastapi import FastAPI\n"
                "from fastapi.testclient import TestClient\n"
                "from flask import Flask\n"
                "from sqlalchemy import create_engine, text\n\n"
                "def test_offline_backend_libraries():\n"
                "    app = FastAPI()\n"
                "    @app.get('/ping')\n"
                "    def ping():\n"
                "        return {'ok': True}\n"
                "    assert TestClient(app).get('/ping').json() == {'ok': True}\n\n"
                "    fapp = Flask(__name__)\n"
                "    @fapp.get('/hello')\n"
                "    def hello():\n"
                "        return 'ok'\n"
                "    assert fapp.test_client().get('/hello').data == b'ok'\n\n"
                "    eng = create_engine('sqlite:///:memory:')\n"
                "    with eng.connect() as conn:\n"
                "        assert conn.execute(text('SELECT 1')).scalar() == 1\n\n"
                "    r = fakeredis.FakeRedis(decode_responses=True)\n"
                "    r.set('k', 'v')\n"
                "    assert r.get('k') == 'v'\n"
            ),
        },
        timeout_seconds=15,
    )
    assert (
        backend_libs_res.status == "passed" and "1 passed" in backend_libs_res.stdout
    ), backend_libs_res
    line = backend_libs_res.stdout.strip().splitlines()[-1]
    print(f"   PASS ({backend_libs_res.duration_ms}ms): {line}")

    print("\nALL 6 LIVE SANDBOX CHECKS PASSED.")


def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
