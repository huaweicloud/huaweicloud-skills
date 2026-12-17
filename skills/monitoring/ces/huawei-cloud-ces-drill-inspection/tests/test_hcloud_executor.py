"""Regression tests for the hcloud argument construction.

Covered defect (issue #1157): the executor passed the region as a bare `region=` flag, without the
`cli-` prefix KooCLI requires, so every instance/metric query failed with an unknown-parameter error.
These tests lock the flag name so it cannot silently regress.
"""

import pytest

import hcloud_executor

# Assembled at import time so the forbidden spelling never appears as a literal in the skill.
FORBIDDEN_REGION_FLAG = "--" + "region="


class _Completed:
    def __init__(self, returncode=0, stdout='{"servers": []}', stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


@pytest.fixture
def capture_cmd(monkeypatch):
    """Capture the argv passed to subprocess.run; returns the mutable holder."""
    seen = {"cmds": []}

    def fake_run(cmd, **kwargs):
        seen["cmds"].append(list(cmd))
        return _Completed()

    monkeypatch.setattr(hcloud_executor.subprocess, "run", fake_run)
    return seen


def test_region_is_passed_as_cli_region(capture_cmd):
    hcloud_executor.run_hcloud(["ECS", "ListServersDetails"], region="cn-north-4")

    cmd = capture_cmd["cmds"][0]
    assert cmd == ["hcloud", "--cli-region=cn-north-4", "ECS", "ListServersDetails"]
    assert not any(arg.startswith(FORBIDDEN_REGION_FLAG) for arg in cmd)


def test_no_region_flag_when_region_absent(capture_cmd):
    hcloud_executor.run_hcloud(["ECS", "ListServersDetails"])

    assert capture_cmd["cmds"][0] == ["hcloud", "ECS", "ListServersDetails"]


def test_json_variant_keeps_cli_region_and_forces_json_output(capture_cmd):
    hcloud_executor.run_hcloud_json(["CES", "ListMetrics"], region="cn-east-2")

    cmd = capture_cmd["cmds"][0]
    assert cmd == [
        "hcloud",
        "--cli-region=cn-east-2",
        "CES",
        "ListMetrics",
        "--cli-output=json",
    ]


def test_parallel_execute_uses_cli_region_for_every_task(capture_cmd):
    tasks = [
        {"key": "ecs", "args": ["ECS", "ListServersDetails"], "region": "cn-north-4"},
        {"key": "rds", "args": ["RDS", "ListInstances"], "region": "cn-east-2"},
        {"key": "ces", "args": ["CES", "ListMetrics"], "region": None},
    ]
    results = hcloud_executor.parallel_execute(tasks, max_workers=2)

    assert {r["key"] for r in results} == {"ecs", "rds", "ces"}
    with_region = [c for c in capture_cmd["cmds"] if "--cli-region=" in " ".join(c)]
    assert "hcloud --cli-region=cn-north-4 ECS ListServersDetails --cli-output=json" in [
        " ".join(c) for c in with_region
    ]
    assert "hcloud --cli-region=cn-east-2 RDS ListInstances --cli-output=json" in [
        " ".join(c) for c in with_region
    ]
    assert not any(arg.startswith(FORBIDDEN_REGION_FLAG) for c in capture_cmd["cmds"] for arg in c)


def test_failed_command_returns_error_dict(monkeypatch):
    monkeypatch.setattr(
        hcloud_executor.subprocess,
        "run",
        lambda cmd, **kwargs: _Completed(returncode=1, stdout="", stderr="error: unknown parameter"),
    )

    out = hcloud_executor.run_hcloud(["ECS", "ListServersDetails"], region="cn-north-4")

    assert "_error" in out
    assert "unknown parameter" in out["_error"]


def test_missing_binary_returns_error_dict(monkeypatch):
    def raise_fnf(cmd, **kwargs):
        raise FileNotFoundError("hcloud")

    monkeypatch.setattr(hcloud_executor.subprocess, "run", raise_fnf)

    out = hcloud_executor.run_hcloud(["ECS", "ListServersDetails"])

    assert out == {"_error": "hcloud not found in PATH"}