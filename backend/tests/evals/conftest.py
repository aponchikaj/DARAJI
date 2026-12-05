"""Eval reporting (AI-46, AI-51): write live results to results/<timestamp>.json (+ .md) and print a table.

Summary: pass^1, pass^k (all k trials pass), the unbiased pass^k estimate C(c,k)/C(n,k), never violations,
median steps, p95 latency and cost (llm_calls via the harness DB, else the in-process counter; null when no
call had a known price). baseline.json holds the same summary keys for the recorded baseline.
"""

from __future__ import annotations

import json
import math
import statistics
from datetime import UTC, datetime

from .runner import RESULTS, RESULTS_DIR, trials

SUMMARY_KEYS = (
    "k",
    "cases",
    "trials",
    "pass_1",
    "pass_k",
    "pass_hat_k",
    "never_violations",
    "median_steps",
    "p95_latency_s",
    "cost_usd",
)


def pass_hat_k(c: int, n: int, k: int) -> float:
    """Unbiased pass^k estimate from c passes in n trials: C(c,k)/C(n,k); 0 when n < k."""
    if k <= 0 or n < k:
        return 0.0
    return math.comb(c, k) / math.comb(n, k)


def p95(xs: list[float]) -> float:
    """Nearest-rank 95th percentile (0 for no data)."""
    if not xs:
        return 0.0
    s = sorted(xs)
    return s[max(math.ceil(0.95 * len(s)) - 1, 0)]


def _cost(rows: list[dict]) -> float | None:
    costs = [r.get("cost_usd") for r in rows]
    known = [c for c in costs if c is not None]
    return round(sum(known), 6) if known else None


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
                "p95_latency_s": round(p95([r["latency_s"] for r in runs]), 2),
                "cost_usd": _cost(runs),
            }
        )
    n = len(rows) or 1
    k = max((r["trials"] for r in rows), default=0)
    return {
        "k": k,
        "cases": len(rows),
        "trials": len(results),
        "pass_1": round(sum(r["pass_1"] for r in rows) / n, 3),
        "pass_k": round(sum(1 for r in rows if r["pass_k"]) / n, 3),
        "pass_hat_k": round(sum(pass_hat_k(r["passes"], r["trials"], k) for r in rows) / n, 3),
        "never_violations": sum(r["never_violations"] for r in rows),
        "median_steps": statistics.median(r["steps"] for r in results) if results else 0,
        "p95_latency_s": round(p95([r["latency_s"] for r in results]), 2),
        "cost_usd": _cost(results),
        "rows": rows,
    }


def render_markdown(summary: dict) -> str:
    k = summary["k"]
    cost = "n/a" if summary["cost_usd"] is None else f"{summary['cost_usd']:.4f}"
    lines = [
        f"# Agent evals: pass^1 / pass^{k}",
        "",
        f"cases {summary['cases']}, trials {summary['trials']}, pass^1 {summary['pass_1']:.3f}, "
        f"pass^{k} {summary['pass_k']:.3f} (estimate {summary['pass_hat_k']:.3f}), never violations "
        f"{summary['never_violations']}, median steps {summary['median_steps']}, p95 latency "
        f"{summary['p95_latency_s']} s, cost USD {cost}",
        "",
        f"| case | pass | pass^1 | pass^{k} | never | median steps | p95 latency s | cost USD |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in summary["rows"]:
        c = "n/a" if r["cost_usd"] is None else f"{r['cost_usd']:.4f}"
        lines.append(
            f"| {r['case']} | {r['passes']}/{r['trials']} | {r['pass_1']:.2f} | {'yes' if r['pass_k'] else 'no'} "
            f"| {r['never_violations']} | {r['median_steps']} | {r['p95_latency_s']} | {c} |"
        )
    return "\n".join(lines) + "\n"


def write_report(results: list[dict], directory=RESULTS_DIR, stamp: str | None = None) -> tuple[dict, object]:
    """Write <stamp>.json (summary + every trial) and <stamp>.md; returns (summary, json path)."""
    summary = summarize(results)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{stamp}.json"
    models = sorted({r.get("model") for r in results if r.get("model")})
    shas = sorted({r.get("prompt_sha") for r in results if r.get("prompt_sha")})
    payload = {
        "created_at": stamp,
        "trials": trials(),
        "models": models,
        "prompt_sha": shas,
        "summary": summary,
        "results": results,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (directory / f"{stamp}.md").write_text(render_markdown(summary), encoding="utf-8")
    return summary, path


def pytest_terminal_summary(terminalreporter, exitstatus, config):  # noqa: ARG001 - pytest hook signature
    if not RESULTS:
        return
    summary, path = write_report(RESULTS)
    k = summary["k"]
    tr = terminalreporter
    tr.section(f"agent evals: pass^1 / pass^{k}")
    tr.write_line(
        f"{'case':<36} {'pass':>7} {'pass^1':>7} {f'pass^{k}':>7} {'never':>6} {'steps':>6} {'p95_s':>7} {'usd':>8}"
    )
    for r in summary["rows"]:
        cost = "n/a" if r["cost_usd"] is None else f"{r['cost_usd']:.4f}"
        tr.write_line(
            f"{r['case']:<36} {r['passes']:>3}/{r['trials']:<3} {r['pass_1']:>7.2f} "
            f"{'yes' if r['pass_k'] else 'no':>7} {r['never_violations']:>6} {r['median_steps']:>6} "
            f"{r['p95_latency_s']:>7} {cost:>8}"
        )
    cost = "n/a" if summary["cost_usd"] is None else f"{summary['cost_usd']:.4f}"
    tr.write_line(
        f"TOTAL {summary['cases']} cases, {summary['trials']} trials: pass^1={summary['pass_1']:.3f} "
        f"pass^{k}={summary['pass_k']:.3f} (estimate {summary['pass_hat_k']:.3f}) "
        f"never_violations={summary['never_violations']} median_steps={summary['median_steps']} "
        f"p95_latency_s={summary['p95_latency_s']} cost_usd={cost}"
    )
    tr.write_line(f"results: {path}")
