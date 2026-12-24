"""Offline security audit: no credential text in diagnostics, strict workflow grants."""
import json
from pathlib import Path
import subprocess

import pytest

from tools.phase2_safety import (
    audit_workflows, changed_paths, dependency_report, reconcile_pip_audit, scan_paths,
)


def test_patterns_scan_changed_only_no_value_leak(tmp_path):
    # Build artificial shaped values at runtime, never put token literals in source.
    fake="gh"+"p_"+"A"*36
    private="-----BEGIN "+"RSA PRIVATE KEY-----"
    generic="password = '"+("z"*24)+"'"
    (tmp_path/"bad.py").write_text(fake+"\n"+private+"\n"+generic)
    (tmp_path/"other.js").write_text(fake)
    (tmp_path/"good.py").write_text("os.environ.get('UPSTOX_ACCESS_TOKEN')\n")
    findings=scan_paths(tmp_path,["bad.py","good.py"])
    assert {f.category for f in findings}=={"github_token","private_key","literal_credential"}
    assert all(f.path=="bad.py" and f.line in (1,2,3) for f in findings)
    assert fake not in str(findings) and generic not in str(findings)
    assert scan_paths(tmp_path,["../outside.py"])[0].category=="unsafe_path"
    (tmp_path/"link.py").symlink_to(tmp_path/"bad.py")
    assert scan_paths(tmp_path,["link.py"])[0].category=="unsafe_path"
    assert not scan_paths(tmp_path,["good.py"])


def test_git_exact_base_and_paths(tmp_path):
    def git(*args):
        return subprocess.run(["git","-C",str(tmp_path),*args],capture_output=True,check=True).stdout
    git("init","-q")
    git("config","user.name","fixture")
    git("config","user.email","fixture@example.invalid")
    (tmp_path/"a.py").write_text("a=1")
    git("add","a.py"); git("commit","-qm","first")
    base=git("rev-parse","HEAD").decode().strip()
    (tmp_path/"a.py").write_text("a=2")
    git("commit","-qam","second")
    assert changed_paths(tmp_path,base)==["a.py"]
    assert changed_paths(tmp_path,None)==["a.py"]
    with pytest.raises(ValueError):
        changed_paths(tmp_path,"not-sha")


def test_workflow_permission_regressions(tmp_path):
    d=tmp_path/".github/workflows"; d.mkdir(parents=True)
    good=d/"ci.yml"; good.write_text("on: pull_request\npermissions: {contents: read}\njobs: {test: {steps: []}}")
    assert not audit_workflows(tmp_path)
    bad=d/"unsafe.yml"; bad.write_text("on: pull_request_target\npermissions: write-all\njobs: {test: {permissions: {contents: write}}}")
    categories={f.category for f in audit_workflows(tmp_path)}
    assert {"unsafe_pull_request_target","workflow_permission_envelope","job_permission_escalation"}<=categories
    bad.write_text("on: pull_request\npermissions: {contents: write}\njobs: {test: {env: {X: '${{ secrets.EXAMPLE }}'}}}")
    categories={f.category for f in audit_workflows(tmp_path)}
    assert {"secret_in_pr_workflow","write_in_pr_workflow"}<=categories
    assert not audit_workflows(Path(__file__).resolve().parents[1])


def test_reconcile_supplied_report_exact_versions_and_no_vulnerability_verdict(tmp_path):
    report=tmp_path/"audit.json"
    report.write_text(json.dumps({"dependencies":[
        {"name":"Some_Pkg","version":"1.0","vulns":[{"id":"fixture-advisory"}]},
        {"name":"other","version":"2.0","vulns":[]},
        {"name":"bad","skip_reason":"not available"},
    ]}))
    current=[{"name":"some-pkg","version":"1.0"},{"name":"other","version":"2.1"},
             {"name":"bad","version":"3.0"},{"name":"missing","version":"4.0"}]
    out=reconcile_pip_audit(report,current,"2026-12-20")
    assert out["matching_audited"]==1 and out["vulnerable_distributions"]==1
    assert out["skipped_or_version_mismatch"]==2 and out["missing"]==1
    assert out["status"]=="supplied_report_incomplete"
    assert out["source_authentication"]=="not_verified"
    assert "fixture-advisory" not in str(out)
    complete=reconcile_pip_audit(report,current[:1],"2026-12-20")
    assert complete["status"]=="supplied_report_reconciled"
    with pytest.raises(ValueError):
        reconcile_pip_audit(report,current,"9999-01-01")


def test_offline_dependency_report_no_vuln_claim(monkeypatch):
    from tools import phase2_safety
    monkeypatch.setattr(phase2_safety.importlib.util,"find_spec",lambda _name:None)
    monkeypatch.setattr(phase2_safety,"inventory",lambda:[{"name":"fixture","version":"1.0"}])
    monkeypatch.setattr(phase2_safety.subprocess,"run",lambda *_a,**_kw:subprocess.CompletedProcess([],0))
    out=dependency_report()
    assert out["vulnerability_audit"]["advisories"] is None
    assert out["vulnerability_audit"]["status"]=="not_audited_no_offline_advisory_report"
    assert out["dependency_consistency"]=="pass" and out["pip_audit_dry_run"]=="tool_unavailable"
