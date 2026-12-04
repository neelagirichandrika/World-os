"""The child-process wrapper: success, invalid files, timeouts, scrubbed environment."""

import os

import pytest
from glb_helpers import box_node, make_glb, scene
from worldos_loader import InvalidAsset, LoaderLimits, WorkerFailure, extract_in_subprocess
from worldos_loader.sandbox import _scrubbed_env, _worker_interpreter


def test_child_process_returns_same_result_as_in_process() -> None:
    from worldos_loader import extract_nodes

    glb = make_glb(scene([box_node("Machine A", (3, 1, 5), (2, 2, 4))]))
    assert extract_in_subprocess(glb) == extract_nodes(glb)


def test_invalid_file_is_reported_with_its_code() -> None:
    with pytest.raises(InvalidAsset) as info:
        extract_in_subprocess(b"not a glb at all, just text")
    assert info.value.code == "not_glb"


def test_oversize_is_rejected_before_starting_a_process() -> None:
    with pytest.raises(InvalidAsset) as info:
        extract_in_subprocess(b"x" * 100, LoaderLimits(max_bytes=10))
    assert info.value.code == "too_large"


def test_timeout_kills_the_child() -> None:
    glb = make_glb(scene([box_node("A", (0, 0, 0), (1, 1, 1))]))
    with pytest.raises(WorkerFailure, match="too long"):
        extract_in_subprocess(glb, timeout_s=0.001)


def _python_cmd(code: str, env: dict[str, str]) -> list[str]:
    # The same interpreter choice the real worker uses (matters on Windows, see sandbox.py).
    return [_worker_interpreter(env), "-c", code]


GREEDY = "b = bytearray(900 * 1024 * 1024); print('allocated')"


def test_memory_limit_stops_a_runaway_child() -> None:
    from worldos_loader.sandbox import run_limited

    env = _scrubbed_env()
    # Control: with room to spare the same program succeeds, so the limit is what stops it below.
    code, out = run_limited(_python_cmd(GREEDY, env), b"", timeout_s=60, memory_mb=4096, env=env)
    assert code == 0 and b"allocated" in out
    code, out = run_limited(_python_cmd(GREEDY, env), b"", timeout_s=60, memory_mb=300, env=env)
    assert code != 0 and b"allocated" not in out


def test_memory_limit_allows_normal_work() -> None:
    from worldos_loader.sandbox import run_limited

    env = _scrubbed_env()
    modest = _python_cmd("b = bytearray(20 * 1024 * 1024); print('allocated')", env)
    code, out = run_limited(modest, b"", timeout_s=30, memory_mb=1024, env=env)
    assert code == 0 and b"allocated" in out


def test_hanging_child_is_killed_at_the_timeout() -> None:
    import time

    from worldos_loader.sandbox import run_limited

    started = time.monotonic()
    with pytest.raises(WorkerFailure, match="too long"):
        env = _scrubbed_env()
        run_limited(
            _python_cmd("import time; time.sleep(60)", env),
            b"",
            timeout_s=1.0,
            memory_mb=1024,
            env=env,
        )
    assert time.monotonic() - started < 15


def test_environment_is_scrubbed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORLDOS_LLM_API_KEY", "placeholder-value")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "placeholder-value")
    monkeypatch.setenv("MY_SERVICE_TOKEN", "placeholder-value")
    env = _scrubbed_env()
    assert "WORLDOS_LLM_API_KEY" not in env
    assert "AWS_SECRET_ACCESS_KEY" not in env
    assert "MY_SERVICE_TOKEN" not in env
    assert env.get("PATH") == os.environ.get("PATH")
