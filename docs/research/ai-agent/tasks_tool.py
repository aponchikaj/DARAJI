"""Render TASKS.md from tasks.json and push the same tasks to ClickUp.

Usage (stdlib only, no install needed):
    python3 tasks_tool.py render                   # writes TASKS.md next to this file
    python3 tasks_tool.py clickup --dry-run        # prints what would be created
    CLICKUP_API_TOKEN=pk_... CLICKUP_SPACE_ID=123 python3 tasks_tool.py clickup

ClickUp: creates folder "DARAJI AI Agent" in the space, one list per epic, one task per item
(assignee, priority, due date, time estimate, tags, markdown description), an "Acceptance"
checklist per task and task dependencies. Re-running skips tasks whose name already exists.
The token is read from the environment only and never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
TBILISI = ZoneInfo("Asia/Tbilisi")
TIER_ORDER = ["critical", "P0", "P1", "P2"]
PRIORITY = {"critical": 1, "P0": 2, "P1": 3, "P2": 4}  # ClickUp: 1 urgent, 2 high, 3 normal, 4 low
DUE = {
    "critical": datetime(2026, 12, 6, 13, 0, tzinfo=TBILISI),
    "P0": datetime(2026, 12, 6, 14, 0, tzinfo=TBILISI),
    "P1": datetime(2026, 12, 13, 18, 0, tzinfo=TBILISI),
}
FOLDER_NAME = "DARAJI AI Agent"
ASSIGNEE_ID = int(os.environ.get("CLICKUP_ASSIGNEE_ID", "188489912"))  # Lazare Mirziashvili
OWNERSHIP_NOTE = (
    "Ownership: `backend/` is Nika's folder and `contracts.py` changes need Nika + Jaba. "
    "Coordinate before merging backend changes (CLAUDE.md: stay in your own folder)."
)


def epics() -> dict[str, dict]:
    return {e["key"]: e for e in DATA["epics"]}


def tasks_sorted() -> list[dict]:
    return sorted(DATA["tasks"], key=lambda t: (TIER_ORDER.index(t["tier"]), t["id"]))


def by_id() -> dict[str, dict]:
    return {t["id"]: t for t in DATA["tasks"]}


def critical_path() -> list[dict]:
    """Critical tasks in dependency order: epic by epic (E1 Groq chain first), dependencies before dependents."""
    crit = {t["id"]: t for t in DATA["tasks"] if t["tier"] == "critical"}
    done: list[str] = []

    def visit(tid: str) -> None:
        if tid in done or tid not in crit:
            return
        for dep in crit[tid]["depends"]:
            visit(dep)
        if tid not in done:
            done.append(tid)

    for t in sorted(crit.values(), key=lambda t: (t["epic"], t["id"])):
        visit(t["id"])
    return [crit[i] for i in done]


PLANS_DIR = HERE.parent.parent / "plans" / "ai" / "tasks"


def plan_link(t: dict) -> str:
    """Relative link to the per-task plan in docs/plans/ai/tasks/, if one exists."""
    found = sorted(PLANS_DIR.glob(f"{t['id']}-*.md")) if PLANS_DIR.exists() else []
    return f"[plan](../../plans/ai/tasks/{found[0].name})" if found else "-"


def task_markdown(t: dict, *, for_clickup: bool = False) -> str:
    ep = epics()[t["epic"]]
    lines = []
    if for_clickup:
        lines += [f"**{t['id']}** · {DATA['meta']['tiers'][t['tier']]}", ""]
    lines += [
        f"**Epic:** {ep['name']}  ",
        f"**Status:** {t.get('status', 'todo')}{' (' + t['status_note'] + ')' if t.get('status_note') else ''} · "
        f"**Tier:** {t['tier']} · **Effort:** {t['effort']} · **Area:** {t['area']}  ",
        f"**Research ids:** {', '.join(t['src'])}  ",
        f"**Depends on:** {', '.join(t['depends']) or 'none'}",
        "",
        "**Why**",
        "",
        t["why"],
        "",
        "**Steps**",
        "",
        *[f"{i}. {s}" for i, s in enumerate(t["steps"], 1)],
        "",
        "**Acceptance criteria**",
        "",
        *[f"- [ ] {a}" for a in t["acceptance"]],
        "",
        "**Files**",
        "",
        *[f"- `{f}`" for f in t["files"]],
        "",
        "**Research**",
        "",
        *[f"- docs/research/ai-agent/{r}" if ".md" in r else f"- {r}" for r in t["refs"]],
    ]
    if t["area"] not in ("frontend", "docs"):
        lines += ["", f"_{OWNERSHIP_NOTE}_"]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------- render


def render() -> Path:
    meta, eps, ts = DATA["meta"], epics(), tasks_sorted()
    counts = {tier: sum(1 for t in ts if t["tier"] == tier) for tier in TIER_ORDER}
    hours = {
        tier: sum(meta["effort_minutes"][t["effort"]] for t in ts if t["tier"] == tier) / 60 for tier in TIER_ORDER
    }
    out = [
        f"# {meta['title']}",
        "",
        f"Generated from `tasks.json` by `tasks_tool.py render` ({meta['date']}). Edit the JSON, not this file.",
        f"Assignee: {meta['assignee']}. Provider decision: {meta['provider_decision']}.",
        "",
        "Research behind every task: `00-current-state.md` (baseline), `01` architecture and context, "
        "`02` RAG and retrieval, `03` security and AP2, `04` evals, observability and vision, `05` Groq fallback.",
        "",
        "## Tiers",
        "",
        "| Tier | Meaning | Tasks | Effort (h, rough) |",
        "| --- | --- | --- | --- |",
        *[f"| {tier} | {meta['tiers'][tier]} | {counts[tier]} | {hours[tier]:.0f} |" for tier in TIER_ORDER],
        "",
        "Reality check: the critical tier alone is about "
        f"{hours['critical']:.0f} hours of work. One person cannot finish it before the 15:00 deadline; "
        "split it with Nika (backend owner) or cut from the bottom of the critical path. Never cut: Policy "
        "independence, audit log, one failure scenario, human approval.",
        "",
        "## Critical path (in dependency order)",
        "",
        *[f"{i}. **{t['id']}** {t['title']} ({t['effort']})" for i, t in enumerate(critical_path(), 1)],
        "",
        "## All tasks",
        "",
        "| ID | Status | Tier | Epic | Title | Effort | Area | Depends | Plan |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        *[
            f"| {t['id']} | {t.get('status', 'todo')} | {t['tier']} | {t['epic']} | {t['title']} | {t['effort']} | "
            f"{t['area']} | {', '.join(t['depends']) or '-'} | {plan_link(t)} |"
            for t in ts
        ],
        "",
    ]
    for key, ep in eps.items():
        out += [f"## {ep['name']}", "", ep["summary"], ""]
        for t in [t for t in ts if t["epic"] == key]:
            out += [f"### {t['id']} {t['title']}", "", task_markdown(t), ""]
    path = HERE / "TASKS.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


# ------------------------------------------------------------------------------------ clickup

API = "https://api.clickup.com/api/v2"


class ClickUp:
    def __init__(self, token: str, dry: bool):
        self.token, self.dry = token, dry

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        if self.dry and method != "GET":
            print(f"  DRY {method} {path} {json.dumps(body or {}, ensure_ascii=False)[:120]}")
            return {"id": f"dry-{abs(hash(path + json.dumps(body or {}))) % 10**8}", "checklist": {"id": "dry-cl"}}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            API + path,
            data=data,
            method=method,
            headers={"Authorization": self.token, "Content-Type": "application/json"},
        )
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    time.sleep(0.65)  # stay under 100 requests/minute
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 4:
                    time.sleep(int(e.headers.get("Retry-After", "10")) + 1)
                    continue
                raise SystemExit(f"ClickUp {method} {path} -> {e.code}: {e.read()[:300]!r}") from None
        raise SystemExit("ClickUp: too many retries")


def push(dry: bool) -> None:
    token = os.environ.get("CLICKUP_API_TOKEN", "")
    if not token and not dry:
        raise SystemExit("Set CLICKUP_API_TOKEN (personal token, pk_...) in the environment.")
    cu = ClickUp(token, dry)
    space_id = os.environ.get("CLICKUP_SPACE_ID", "")
    if not space_id:
        if dry:
            space_id = "dry-space"
        else:
            teams = cu.call("GET", "/team")["teams"]
            for team in teams:
                for s in cu.call("GET", f"/team/{team['id']}/space?archived=false")["spaces"]:
                    print(f"space {s['id']}  {s['name']}  (workspace {team['name']})")
            raise SystemExit("Pick a space and set CLICKUP_SPACE_ID.")

    folders = [] if dry else cu.call("GET", f"/space/{space_id}/folder?archived=false")["folders"]
    folder = next((f for f in folders if f["name"] == FOLDER_NAME), None)
    if folder is None:
        folder = cu.call("POST", f"/space/{space_id}/folder", {"name": FOLDER_NAME})
        folder.setdefault("lists", [])
    print(f"folder {FOLDER_NAME}: {folder['id']}")

    created: dict[str, str] = {}  # AI-xx -> clickup task id
    for key, ep in epics().items():
        lst = next((x for x in folder.get("lists", []) if x["name"] == ep["name"]), None)
        if lst is None:
            lst = cu.call("POST", f"/folder/{folder['id']}/list", {"name": ep["name"], "content": ep["summary"]})
        existing = (
            {}
            if dry or str(lst["id"]).startswith("dry")
            else {
                t["name"]: t["id"]
                for t in cu.call("GET", f"/list/{lst['id']}/task?include_closed=true&subtasks=true")["tasks"]
            }
        )
        print(f"list {ep['name']}: {lst['id']}")
        for t in [t for t in tasks_sorted() if t["epic"] == key]:
            name = f"{t['id']} {t['title']}"
            if name in existing:
                created[t["id"]] = existing[name]
                print(f"  skip (exists) {name}")
                continue
            body = {
                "name": name,
                "markdown_content": task_markdown(t, for_clickup=True),
                "assignees": [ASSIGNEE_ID],
                "priority": PRIORITY[t["tier"]],
                "time_estimate": DATA["meta"]["effort_minutes"][t["effort"]] * 60_000,
                "tags": ["ai-agent", t["tier"].lower(), t["area"].replace("+", "-"), t["epic"].lower()],
            }
            if t["tier"] in DUE:
                body |= {"due_date": int(DUE[t["tier"]].timestamp() * 1000), "due_date_time": True}
            task = cu.call("POST", f"/list/{lst['id']}/task", body)
            created[t["id"]] = task["id"]
            cl = cu.call("POST", f"/task/{task['id']}/checklist", {"name": "Acceptance criteria"})
            for item in t["acceptance"]:
                cu.call("POST", f"/checklist/{cl['checklist']['id']}/checklist_item", {"name": item})
            print(f"  created {name}")

    for t in DATA["tasks"]:
        for dep in t["depends"]:
            if t["id"] in created and dep in created:
                cu.call("POST", f"/task/{created[t['id']]}/dependency", {"depends_on": created[dep]})
    print(f"done: {len(created)} tasks")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["render", "clickup"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.cmd == "render":
        print(render())
    else:
        push(a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
