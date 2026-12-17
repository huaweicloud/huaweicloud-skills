"""Exit-code contract tests for inspect_cli.py.

Covered defects (issue #1157):
  1. `cmd_smoke` returned False on a failed connectivity check, but `main()` ignored the return value
     and always exited 0 — a broken environment looked like a passing smoke test.
  2. `cmd_inspect` collected 0 instances, printed a warning, generated an empty report and exited 0.

The CLI now exits non-zero with a readable classification: [E-CONFIG] / [E-CONNECT] / [E-COLLECT] /
[E-RUNTIME].
"""

import argparse
import subprocess
import sys
from pathlib import Path

import pytest

import inspect_cli

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPT = SKILL_DIR / "scripts" / "inspect_cli.py"
INPUT_JSON = SKILL_DIR / "references" / "input.json"


def _args(config: "str | Path" = INPUT_JSON, output=None):
    return argparse.Namespace(config=str(config), output=output)


@pytest.fixture
def fake_inspect_pipeline(monkeypatch, tmp_path):
    """Stub every stage of `inspect` so no network call and no real report is produced."""
    report = tmp_path / "report.html"

    monkeypatch.setattr(
        inspect_cli, "collect_all_status",
        lambda config: {"ecs": [{"instance_id": "i-1", "status": "ACTIVE"}]},
    )
    monkeypatch.setattr(
        inspect_cli, "judge_all_instances",
        lambda instances, rules: {"global": {"summary": "1 normal / 0 abnormal"}, "instances": []},
    )
    monkeypatch.setattr(inspect_cli, "load_metrics", lambda: {"ecs": {}})
    monkeypatch.setattr(inspect_cli, "build_metric_lookup", lambda data: {})
    monkeypatch.setattr(
        inspect_cli, "collect_all_metrics",
        lambda instances, rules, lookup, start, end, rt: {"ecs": [{"metric": "cpu_util"}]},
    )
    monkeypatch.setattr(inspect_cli, "build_topology", lambda judgment: {"regions": []})
    monkeypatch.setattr(
        inspect_cli, "build_report",
        lambda **kwargs: str(report),
    )
    return report


def test_inspect_success_exits_zero(fake_inspect_pipeline):
    rc = inspect_cli.cmd_inspect(_args(output="/tmp/does-not-matter"))

    assert rc == inspect_cli.EXIT_OK


def test_inspect_with_zero_instances_fails_and_writes_no_report(monkeypatch, capsys):
    def fail_if_called(**kwargs):
        raise AssertionError("report must not be generated when nothing was collected")

    monkeypatch.setattr(inspect_cli, "collect_all_status", lambda config: {})
    monkeypatch.setattr(inspect_cli, "build_report", fail_if_called)

    rc = inspect_cli.cmd_inspect(_args())

    out = capsys.readouterr().out
    assert rc == inspect_cli.EXIT_COLLECT
    assert rc != 0
    assert "[E-COLLECT]" in out
    assert "0 instances" in out


def test_inspect_missing_config_fails_with_config_classification(capsys):
    rc = inspect_cli.cmd_inspect(_args(config="/nonexistent/input.json"))

    assert rc == inspect_cli.EXIT_CONFIG
    assert "[E-CONFIG]" in capsys.readouterr().out


def test_smoke_unavailable_hcloud_fails(monkeypatch, capsys):
    monkeypatch.setattr(inspect_cli, "check_hcloud", lambda cmd: False)

    rc = inspect_cli.cmd_smoke(_args())

    assert rc == inspect_cli.EXIT_CONNECT
    assert "[E-CONNECT]" in capsys.readouterr().out


def test_smoke_unreachable_region_fails(monkeypatch, capsys):
    monkeypatch.setattr(inspect_cli, "check_hcloud", lambda cmd: True)
    monkeypatch.setattr(
        inspect_cli, "run_hcloud_json",
        lambda args, **kwargs: {"_error": "connect timeout"},
    )

    rc = inspect_cli.cmd_smoke(_args())

    assert rc == inspect_cli.EXIT_CONNECT
    assert "[E-CONNECT]" in capsys.readouterr().out


def test_smoke_success_exits_zero(monkeypatch):
    monkeypatch.setattr(inspect_cli, "check_hcloud", lambda cmd: True)
    monkeypatch.setattr(inspect_cli, "run_hcloud_json", lambda args, **kwargs: {"servers": []})

    assert inspect_cli.cmd_smoke(_args()) == inspect_cli.EXIT_OK


def test_main_propagates_nonzero_exit_to_the_process():
    """`main()` must sys.exit with the handler's code, not fall through to 0."""
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "smoke", "/nonexistent/input.json"],
        capture_output=True, text=True, timeout=60, cwd=str(SCRIPT.parent),
    )

    assert proc.returncode == inspect_cli.EXIT_CONFIG
    assert "[E-CONFIG]" in proc.stdout