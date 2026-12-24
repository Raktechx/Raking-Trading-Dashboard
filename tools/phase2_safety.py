"""Offline Phase-2 safety checks; never print matching secret bytes.

Dependency inventory/dry-run is not a vulnerability verdict. A dated,
independently supplied pip-audit JSON result can be reconciled offline
against the exact installed inventory without making advisory requests.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import date
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

import yaml

# Scan common high-confidence formats plus quoted literal credential assignments.
# Compiled patterns never include a credential value.
PATTERNS = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    "cloud_access_key": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "telegram_bot_token": re.compile(r"\b[0-9]{8,12}:[A-Za-z0-9_-]{30,}\b"),
    "jwt_like": re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{20,}\b"),
    "api_token": re.compile(r"\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{24,}|AIza[A-Za-z0-9_-]{35})\b"),
}
ASSIGNMENT = re.compile(
    r"(?i)(?:\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|"
    r"[a-z_]*(?:password|secret|token))\b)[\"']?\s*[:=]\s*[\"']"
    r"([A-Za-z0-9_+/=.:~-]{16,})[\"']"
)
# Explicitly recognizable placeholders; no blanket exemption for tests.
# Patterns with token-prefix format always remain findings.
_PLACEHOLDER = re.compile(r"(?i)^(?:example|placeholder|dummy|fake|test)[_-](?:only|value|token|secret|password|key|credential)[_-](?:redacted|fixture|not-real|[x0-9]+)$")
_TEXT_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".jsonl", ".html",
                  ".css", ".svg", ".txt", ".md", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".sh",
                  ".csv", ".xml", ".env", ".lock", ".sql", ".service"}
_MAX_FILE_BYTES = 16 * 1024 * 1024
_HEX = re.compile(r"^[0-9a-f]{40,64}$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,150}$")
_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+!~-]{0,150}$")

# Explicit Phase-1 accepted workflow capability envelope. Any broader
# permissions or unexpected write-bearing workflow needs separate review.
WORKFLOW_PERMISSIONS = {
    "backtest.yml": {"contents": "write"},
    "ci.yml": {"contents": "read"},
    "coverage.yml": {"contents": "read"},
    "dashboard-pages.yml": {"contents": "read", "pages": "write", "id-token": "write"},
    "master-ledger-backup.yml": {"contents": "write"},
    "master-operations-health.yml": {"contents": "write", "actions": "read"},
    "master-weekly-research.yml": {"contents": "write"},
    "next-dashboard-checks.yml": {"contents": "read"},
    "scan.yml": {"contents": "write", "actions": "write"},
    "swing.yml": {"contents": "write"},
    "test.yml": {"contents": "read"},
    "types.yml": {"contents": "read"},
    "wake.yml": {},
    "watchdog.yml": {"contents": "read", "actions": "write"},
    "phase2-safety.yml": {"contents": "read"},
}


@dataclass(frozen=True)
class Finding:
    """Safe diagnostic only; never includes the matched text."""
    path: str
    line: int | None
    category: str


def changed_paths(root: Path, base: str | None) -> list[str]:
    """Explicit Git base comparison; no repository write or fetch."""
    args = ["git", "-C", str(root)]
    if base is not None:
        if not _HEX.fullmatch(base):
            raise ValueError("Expected an exact base commit SHA")
        cmd = args + ["diff", "--name-only", "-z", "--diff-filter=ACMR", base, "HEAD", "--"]
    else:
        cmd = args + ["ls-files", "-z"]
    raw = subprocess.run(cmd, capture_output=True, check=True, timeout=30).stdout
    return [p.decode("utf-8") for p in raw.split(b"\0") if p]


def scan_paths(root: Path, paths: Iterable[str]) -> list[Finding]:
    """Scan only selected changed text sources. Fail closed on unsafe paths."""
    root = root.resolve()
    findings: list[Finding] = []
    for raw in sorted(set(paths)):
        rel = Path(raw)
        # Do not print an untrusted path if its syntax itself is dangerous.
        if rel.is_absolute() or ".." in rel.parts or any(ord(c)<32 for c in raw):
            findings.append(Finding("<invalid path>", None, "unsafe_path"))
            continue
        if rel.suffix.lower() not in _TEXT_SUFFIXES and rel.name not in {"Dockerfile", "Makefile", ".gitignore", ".env"}:
            continue
        path = root / rel
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            findings.append(Finding(raw, None, "unsafe_path"))
            continue
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                findings.append(Finding(raw, None, "text_size_limit"))
                continue
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            findings.append(Finding(raw, None, "cannot_scan_text"))
            continue
        for line_no, line in enumerate(content.splitlines(), 1):
            for kind, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append(Finding(raw, line_no, kind))
            for match in ASSIGNMENT.finditer(line):
                if not _PLACEHOLDER.fullmatch(match.group(1)):
                    findings.append(Finding(raw, line_no, "literal_credential"))
        # Double-check a credential could not have been split by normal lines
        # in a standard PEM block (start line is already matched).
    return sorted(set(findings), key=lambda f: (f.path, f.line or 0, f.category))


def _bounded_permissions(value: Any, allowed: Mapping[str, str]) -> bool:
    if not isinstance(value, dict):
        return False
    order = {"none": 0, "read": 1, "write": 2}
    return all(key in allowed and mode in order and order[mode] <= order[allowed[key]]
               for key, mode in value.items())


def audit_workflows(root: Path) -> list[Finding]:
    """Recheck declared token grants and unsafe event/credential combination."""
    directory = root / ".github/workflows"
    findings = []
    if not directory.is_dir() or directory.is_symlink():
        return [Finding(".github/workflows", None, "workflow_directory_missing")]
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in {".yaml", ".yml"}:
            continue
        rel = str(path.relative_to(root))
        allowed = WORKFLOW_PERMISSIONS.get(path.name, {"contents": "read"})
        try:
            if path.is_symlink() or path.stat().st_size > _MAX_FILE_BYTES:
                raise ValueError("unsafe workflow")
            body = path.read_text(encoding="utf-8")
            value = yaml.safe_load(body)
            if not isinstance(value, dict) or not isinstance(value.get("jobs"), dict):
                raise ValueError("invalid workflow shape")
            if not _bounded_permissions(value.get("permissions"), allowed):
                findings.append(Finding(rel, None, "workflow_permission_envelope"))
            trigger = value.get("on", value.get(True))  # YAML 1.1 parses bare on as bool.
            events = set(trigger) if isinstance(trigger, (dict,list)) else {trigger}
            if "pull_request_target" in events:
                findings.append(Finding(rel, None, "unsafe_pull_request_target"))
            if "pull_request" in events:
                if re.search(r"\$\{\{\s*secrets\.", body, re.I):
                    findings.append(Finding(rel, None, "secret_in_pr_workflow"))
                if isinstance(value.get("permissions"), dict) and "write" in value["permissions"].values():
                    findings.append(Finding(rel, None, "write_in_pr_workflow"))
            for job in value["jobs"].values():
                if not isinstance(job, dict):
                    raise ValueError("invalid job")
                if "permissions" in job:
                    inherited = value.get("permissions")
                    granted = inherited if isinstance(inherited, dict) else {}
                    if not _bounded_permissions(job["permissions"], granted):
                        findings.append(Finding(rel, None, "job_permission_escalation"))
                if "pull_request" in events and isinstance(job.get("permissions"), dict) and "write" in job["permissions"].values():
                    findings.append(Finding(rel, None, "write_in_pr_job"))
        except (OSError, TypeError, ValueError, yaml.YAMLError):
            findings.append(Finding(rel, None, "invalid_workflow"))
    return sorted(set(findings), key=lambda f: (f.path, f.category))


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def inventory() -> list[dict[str, str]]:
    """Installed distribution names and versions only; no direct URLs/metadata."""
    records = {}
    for distribution in metadata.distributions():
        name = distribution.metadata.get("Name", "")
        version = distribution.version
        if _NAME.fullmatch(name) and _VERSION.fullmatch(version):
            records[_normalize(name)] = version
    return [{"name": name, "version": version} for name,version in sorted(records.items())]


def reconcile_pip_audit(path: Path, current: list[dict[str, str]], advisory_as_of: str) -> dict[str, Any]:
    """Offline reconcile an independent pip-audit JSON file against inventory.

    Does not authenticate advisory source or guarantee freshness. Reports
    matching, skipped/missing and vulnerability counts without descriptions/URLs.
    """
    if date.fromisoformat(advisory_as_of).isoformat() != advisory_as_of or date.fromisoformat(advisory_as_of) > date.today():
        raise ValueError("Invalid advisory date")
    if path.is_symlink() or path.stat().st_size > _MAX_FILE_BYTES:
        raise ValueError("Unsafe audit report")
    raw = path.read_bytes()
    body = json.loads(raw)
    records = body.get("dependencies") if isinstance(body, dict) else body
    if not isinstance(records, list):
        raise ValueError("Expected pip-audit JSON list")
    expected = {row["name"]: row["version"] for row in current}
    audited: set[str] = set()
    vulnerable: set[str] = set()
    skipped: set[str] = set()
    advisory_count = 0
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("Invalid audit dependency")
        name = row.get("name")
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("Invalid audit name")
        name = _normalize(name)
        if name not in expected:
            continue
        if name in audited or name in skipped:
            raise ValueError("Duplicate audit dependency")
        if row.get("version") != expected[name] or row.get("skip_reason") or not isinstance(row.get("vulns"), list):
            skipped.add(name)
            continue
        audited.add(name)
        count = len(row["vulns"])
        if count:
            vulnerable.add(name)
            advisory_count += count
    missing = set(expected) - audited - skipped
    return {"status": "supplied_report_reconciled" if not skipped and not missing else "supplied_report_incomplete",
            "advisory_as_of": advisory_as_of, "report_sha256": hashlib.sha256(raw).hexdigest(),
            "matching_audited": len(audited), "skipped_or_version_mismatch": len(skipped),
            "missing": len(missing), "vulnerable_distributions": len(vulnerable),
            "advisories": advisory_count, "source_authentication": "not_verified"}


def dependency_report(*, audit_report: Path | None = None, advisory_as_of: str | None = None) -> dict[str, Any]:
    """Offline dependency health plus pip-audit dry inventory when installed."""
    current = inventory()
    check = subprocess.run([sys.executable, "-m", "pip", "check"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    # Deliberately no advisory query. pip-audit --dry-run --local gathers
    # installed dependencies without auditing; logs are not echoed.
    dry = "tool_unavailable"
    if importlib.util.find_spec("pip_audit") is not None:
        with tempfile.TemporaryDirectory(prefix="phase2-audit-offline-") as temp:
            # Empty HTTP cache and a Python socket guard ensure this dry run
            # cannot query an advisory service even if its behavior changes.
            guard = Path(temp) / "sitecustomize.py"
            guard.write_text(
                "import socket\n"
                "def denied(*args, **kwargs):\n    raise OSError('offline dependency inventory')\n"
                "socket.socket.connect = denied\nsocket.socket.connect_ex = denied\n"
                "socket.create_connection = denied\nsocket.getaddrinfo = denied\n",
                encoding="utf-8",
            )
            env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "SYSTEMROOT") if k in os.environ}
            env.update(HOME=temp, PYTHONPATH=temp, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
            result = subprocess.run([sys.executable, "-m", "pip_audit", "--local", "--dry-run",
                                     "--cache-dir", str(Path(temp) / "cache"), "--progress-spinner", "off"],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, env=env)
            dry = "completed_no_advisory_query" if result.returncode==0 else "dry_run_failed"
    status = {"status": "not_audited_no_offline_advisory_report", "advisories": None,
              "source_authentication": "not_verified"}
    if audit_report is not None:
        if advisory_as_of is None:
            raise ValueError("A supplied audit report needs its advisory date")
        status = reconcile_pip_audit(audit_report, current, advisory_as_of)
    return {"installed": current, "installed_count": len(current),
            "dependency_consistency": "pass" if check.returncode == 0 else "fail",
            "pip_audit_dry_run": dry, "vulnerability_audit": status,
            "limitation": "Offline inventory/dry-run cannot establish whether vulnerabilities exist."}


def main(argv: list[str] | None = None) -> int:
    """Generate safe JSON audit artifact and fail on detected source/permission issues."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--base", help="Exact base SHA; omit to scan tracked text")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit-report", type=Path)
    parser.add_argument("--advisory-as-of")
    args = parser.parse_args(argv)
    try:
        secrets = scan_paths(args.root, changed_paths(args.root, args.base))
        workflow = audit_workflows(args.root)
        dependency = dependency_report(audit_report=args.audit_report, advisory_as_of=args.advisory_as_of)
    except (OSError, subprocess.SubprocessError, ValueError, UnicodeError):
        parser.exit(2, "Safety audit unavailable; source, inventory or report rejected.\n")
    output = {"secret_pattern_findings": [asdict(f) for f in secrets],
              "workflow_findings": [asdict(f) for f in workflow], "dependencies": dependency}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print(f"Safety checks: {len(secrets)} credential-pattern findings; {len(workflow)} workflow findings; "
          f"dependency consistency {dependency['dependency_consistency']}; advisory audit "
          f"{dependency['vulnerability_audit']['status']}.")
    if secrets or workflow or dependency["dependency_consistency"] != "pass":
        return 1
    if dependency["vulnerability_audit"].get("vulnerable_distributions", 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
