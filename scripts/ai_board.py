"""AI status board + gated auto-merge. Runs in GitHub Actions with GITHUB_TOKEN (no AI keys, no secrets printed).

Reads PRs/issues via the GitHub API, works out who approved what AFTER the latest push, writes one status
issue ("STATUS BOARD") for the owner, and (only if repo variable AUTO_MERGE == "on") squash-merges a PR
when ALL four AIs approved the current head and CI is green. Rules: see AI_TASKS.md "Automatic board".
"""
import json, os, re, subprocess
from datetime import datetime, timezone, timedelta

REPO = os.environ.get("GITHUB_REPOSITORY", "Raktechx/Raking-Trading-Dashboard")
AIS = ["Claude", "ChatGPT", "Muse", "Copilot"]
AUTO = os.environ.get("AUTO_MERGE", "off").strip().lower() == "on"
DRY = os.environ.get("BOARD_DRY", "") == "1"
VERDICT = re.compile(r"\b(Approve|Object)\s*:\s*(Claude|ChatGPT|Muse|Copilot)\b", re.I)
PROTECTED = (".github/workflows/", "scripts/ai_board.py")   # these never auto-merge
IST = timezone(timedelta(hours=5, minutes=30))

def gh(*args, method="GET", fields=None):
    cmd = ["gh", "api", "-X", method, *args]
    for k, v in (fields or {}).items():
        cmd += ["-f", f"{k}={v}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:300])
    return json.loads(r.stdout) if r.stdout.strip() else None

def pages(path):
    out = gh("--paginate", f"{path}{'&' if '?' in path else '?'}per_page=100")
    return out if isinstance(out, list) else [out]

def verdicts(comments, since=""):
    """Latest verdict per AI from comments created after `since` (ISO). First verdict in first 300 chars counts."""
    v = {}
    for c in comments:
        if c["created_at"] <= since:
            continue
        m = VERDICT.search(c["body"][:300])
        if m:
            v[m.group(2).capitalize() if m.group(2).lower() != "chatgpt" else "ChatGPT"] = m.group(1).lower()
    return v

def owner_of(ref):
    m = re.match(r"ai/([a-z]+)/", ref)
    return {"claude": "Claude", "chatgpt": "ChatGPT", "muse": "Muse", "copilot": "Copilot"}.get(m.group(1)) if m else None

def ci_state(sha):
    runs = gh(f"repos/{REPO}/commits/{sha}/check-runs")["check_runs"]
    if not runs:
        return "none"
    if any(r["conclusion"] in ("failure", "cancelled", "timed_out", "action_required") for r in runs):
        return "red/blocked"
    return "green" if all(r["conclusion"] == "success" for r in runs) else "running"

def main():
    prs = gh(f"repos/{REPO}/pulls?state=open&per_page=50")
    rows, asks, merged_now = [], {a: [] for a in AIS}, []
    for p in prs:
        n, sha, ref = p["number"], p["head"]["sha"], p["head"]["ref"]
        commit_time = gh(f"repos/{REPO}/commits/{sha}")["commit"]["committer"]["date"]
        v = verdicts(pages(f"repos/{REPO}/issues/{n}/comments"), commit_time)
        own = owner_of(ref)
        if own and v.get(own) != "object":
            v.setdefault(own, "approve")          # author counts unless it objected
        ci = ci_state(sha)
        files = [f["filename"] for f in pages(f"repos/{REPO}/pulls/{n}/files")]
        protected = any(f.startswith(PROTECTED) for f in files)
        objs = [a for a in AIS if v.get(a) == "object"]
        missing = [a for a in AIS if a not in v]
        state = ("MERGE-READY" if not objs and not missing and ci == "green" and not p["draft"]
                 else "OBJECTION" if objs else "WAITING" if missing else "CI/BLOCKED")
        for a in missing:
            asks[a].append(f"review PR #{n} (head {sha[:7]})")
        if objs:
            asks[own or objs[0]].append(f"fix PR #{n} (objections: {', '.join(objs)}), then say so on the PR")
            for a in objs:
                if a != own:
                    asks[a].append(f"re-check PR #{n} after the fix")
        if state == "MERGE-READY" and AUTO and not protected and p["mergeable_state"] in ("clean", "unstable"):
            if not DRY:
                try:
                    gh(f"repos/{REPO}/pulls/{n}/merge", method="PUT",
                           fields={"merge_method": "squash", "sha": sha,
                                   "commit_title": f"{p['title']} (#{n})",
                                   "commit_message": "Auto-merged: all four AIs approved the current head and CI is green (AI_TASKS.md, Automatic board)."})
                    merged_now.append(n); state = "MERGED NOW"
                except RuntimeError as e:
                    state = f"MERGE FAILED ({e})"[:60]
        elif state == "MERGE-READY" and protected:
            state = "MERGE-READY (protected files: owner merges)"
        rows.append((n, p["title"][:55], ref, sha[:7], ci, " ".join(f"{a[:2]}:{'✅' if v.get(a)=='approve' else '❌' if v.get(a)=='object' else '·'}" for a in AIS), state))

    # plan approvals on WP issues
    plans = []
    for i in pages(f"repos/{REPO}/issues?state=open&labels=ai-task"):
        if "pull_request" in i or not re.match(r"WP\d+", i["title"]):
            continue
        v = verdicts(pages(f"repos/{REPO}/issues/{i['number']}/comments"))
        lead = re.search(r"lead (\w+)", i["title"], re.I)
        if lead and lead.group(1).capitalize() in AIS:
            v.setdefault(lead.group(1).capitalize(), "approve")
        miss = [a for a in AIS if v.get(a) != "approve"]
        plans.append((i["number"], i["title"][:48], miss))
        for a in miss:
            asks[a].append(f"plan #{i['number']} approve/object")

    try:
        live = json.load(open("data/live_state.json"))
        livetxt = f"{live.get('updated')} · {live.get('market')}"
    except Exception:
        livetxt = "unknown"
    now = datetime.now(IST).strftime("%d %b %Y %H:%M IST")
    L = [f"## STATUS BOARD (auto) — {now}", f"Live scan state: {livetxt}  ·  Auto-merge: **{'ON' if AUTO else 'OFF'}**", "",
         "### Open pull requests", "| PR | what | CI | Cl/Ch/Mu/Co | state |", "|---|---|---|---|---|"]
    L += [f"| #{n} | {t} | {ci} | {ap} | {st} |" for n, t, ref, sha, ci, ap, st in rows] or ["| – | none open | | | |"]
    L += ["", "### What to ask which AI (copy one line to that AI)"]
    for a in AIS:
        L.append(f"- **{a}**: " + ("; ".join(asks[a][:8]) if asks[a] else "nothing pending"))
    L += ["", "Line to paste to an AI: `Check the STATUS BOARD issue on Raktechx/Raking-Trading-Dashboard, do your items, reply on GitHub.`", "",
          "### Work-package plan approvals still missing"]
    L += [f"- #{n} {t}: missing {', '.join(m) if m else 'none (approved)'}" for n, t, m in plans] or ["- none"]
    if merged_now:
        L += ["", "Merged by this run: " + ", ".join(f"#{n}" for n in merged_now)]
    L += ["", "_Rules: an approval is the latest `Approve: <name>` after the last push; the PR author counts as approving unless it posted `Object`. Protected files (workflows, this script) are never auto-merged._"]
    body = "\n".join(L)
    if DRY:
        print(body); return
    iss = [i for i in pages(f"repos/{REPO}/issues?state=open&labels=board") if "pull_request" not in i]
    if iss:
        gh(f"repos/{REPO}/issues/{iss[0]['number']}", method="PATCH", fields={"body": body})
    else:
        gh(f"repos/{REPO}/issues", method="POST", fields={"title": "STATUS BOARD (auto, do not edit)", "body": body, "labels[]": "board"})

if __name__ == "__main__":
    main()
