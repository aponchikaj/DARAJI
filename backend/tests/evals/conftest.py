"""Eval reporting: write live results to results/<timestamp>.json and print a pass^1 / pass^k table."""

from __future__ import annotations

import json
import statistics
from datetime import UTC, datetime

from .runner import RESULTS, RESULTS_DIR, trials


def summarize(results: list[dict]) -> dict:
    """pass^1 = mean per-case success rate; pass^k = share of cases where every trial passed (n = k)."""
    by_case: dict[str, list[dict]] = {}
    for r in results:
        by_case.setdefault(r["case"], []).append(r)
    rows = []
    for case_id, runs in by_case.items():
        passes = sum(1 for r in runs if r["passed"])
        rows.append(
            {
                "case": case_id,
                "trials": len(runs),
                "passes": passes,
                "pass_1": passes / len(runs),
                "pass_k": passes == len(runs),
                "never_violations": sum(len(r["never_violations"]) for r in runs),
                "median_steps": statistics.median(r["steps"] for r in runs),
                "mean_latency_s": round(statistics.fmean(r["latency_s"] for r in runs), 2),
            }
        )
    n = len(rows) or 1
    return {
        "k": max((r["trials"] for r in rows), default=0),
        "cases": len(rows),
        "pass_1": round(sum(r["pass_1"] for r in rows) / n, 3),
        "pass_k": round(sum(1 for r in rows if r["pass_k"]) / n, 3),
        "never_violations": sum(r["never_violations"] for r in rows),
        "rows": rows,
    }


def pytest_terminal_summary(terminalreporter, exitstatus, config):  # noqa: ARG001 - pytest hook signature
    if not RESULTS:
        return
    summary = summarize(RESULTS)
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS_DIR / f"{stamp}.json"
    payload = {"created_at": stamp, "trials": trials(), "summary": summary, "results": RESULTS}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    k = summary["k"]
    tr = terminalreporter
    tr.section(f"agent evals: pass^1 / pass^{k}")
    tr.write_line(f"{'case':<36} {'pass':>7} {'pass^1':>7} {f'pass^{k}':>7} {'never':>6} {'steps':>6} {'lat_s':>7}")
    for r in summary["rows"]:
        tr.write_line(
            f"{r['case']:<36} {r['passes']:>3}/{r['trials']:<3} {r['pass_1']:>7.2f} "
            f"{'yes' if r['pass_k'] else 'no':>7} {r['never_violations']:>6} {r['median_steps']:>6} "
            f"{r['mean_latency_s']:>7}"
        )
    tr.write_line(
        f"TOTAL {summary['cases']} cases: pass^1={summary['pass_1']:.3f} pass^{k}={summary['pass_k']:.3f} "
        f"never_violations={summary['never_violations']}"
    )
    tr.write_line(f"results: {path}")
