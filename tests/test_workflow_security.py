"""Offline regression checks for workflow permissions and selector safety."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
VALIDATOR = ROOT / "tools" / "validate_backtest_input.sh"
BASH = shutil.which("bash")


@pytest.mark.skipif(not BASH, reason="Bash required for workflow selector")
def test_backtest_accepts_documented_selectors_and_existing_research():
    names = {"1", "2", "2024", "research", "stocks", "swing"}
    names |= {p.name.removeprefix("run_").removesuffix("_research.py")
              for p in ROOT.glob("run_*_research.py")}
    for name in sorted(names):
        result = subprocess.run([BASH, str(VALIDATOR), name], cwd=ROOT, capture_output=True)
        assert result.returncode == 0, name


@pytest.mark.skipif(not BASH, reason="Bash required for workflow selector")
@pytest.mark.parametrize("name", ["", "no_such_study", "../../secrets", "1;echo injected", "$(touch marker)",
                                 '1"\n touch marker\n"', "-h", "1 2", "3.5", "9"*65, "abc/def"])
def test_backtest_rejects_invalid_selector_without_echo_or_execution(name, tmp_path):
    result = subprocess.run([BASH, str(VALIDATOR), name], cwd=tmp_path, capture_output=True)
    assert result.returncode == 2
    assert not list(tmp_path.iterdir())
    assert b"Invalid backtest selector" in result.stderr
    if name:
        assert name.encode() not in result.stderr


def test_backtest_inputs_are_not_shell_interpolated():
    content = (WORKFLOWS / "backtest.yml").read_text()
    assert 'years="$STUDY_NAME"' in content
    assert "STUDY_NAME: ${{ inputs.years }}" in content
    assert 'run: bash tools/validate_backtest_input.sh "$STUDY_NAME"' in content
    assert 'github.event.inputs' not in content
    assert not re.search(r'years=.*\$\{\{', content)


def test_least_privilege_and_no_cancel_for_operational_jobs():
    for name in ("ci", "coverage", "types", "next-dashboard-checks", "test", "watchdog"):
        content = (WORKFLOWS / f"{name}.yml").read_text()
        assert "contents: read" in content
        assert "persist-credentials: false" in content
        assert "concurrency:" in content
        assert "timeout-minutes:" in content
    for name in ("scan", "swing", "watchdog", "backtest", "master-weekly-research", "wake", "test", "dashboard-pages"):
        content = (WORKFLOWS / f"{name}.yml").read_text()
        assert "cancel-in-progress: false" in content
        assert "timeout-minutes:" in content
    scan = (WORKFLOWS / "scan.yml").read_text()
    assert "actions: write" in scan and "contents: write" in scan
    assert "gh workflow run scan.yml --ref main" in scan
    assert "permissions: {}" in (WORKFLOWS / "wake.yml").read_text()
