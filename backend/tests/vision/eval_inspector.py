"""AI-58: run the real Inspector on the labeled photo set and report money-relevant error rates.

Pure metric functions (offline, tested in tests/vision/test_vision_set.py) plus a live runner:

    cd backend
    uv run python -m tests.vision.eval_inspector --split test --repeats 3            # needs a vision key
    uv run python -m tests.vision.eval_inspector --split dev --no-reference --repeats 1

Each labeled photo becomes an Order stub for its catalog product; the verdict goes through the production
settlement table (policy/settlement.py, called, never changed) and the resulting action is scored:

- false capture  = capture_full when the truth is major or wrong (the costly error);
- wrongful release = release when the truth is ok or minor;
- minor_as_ok    = capture_full on a minor defect (a missed 15% offer, reported separately);
- consistency    = share of photos whose repeated runs gave the same action.

With 0 errors in n trials the 95% upper bound is 1 - 0.05**(1/n) (about 3/n): never claim "0% errors".
Results (ids, classes, action labels only: no prompts, no keys) go to tests/vision/results/<date>-<model>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = HERE / "labels.csv"
COLUMNS = ["path", "order_product_id", "true_class", "split", "reuse_of", "device", "lighting", "notes"]
CLASSES = ("ok", "minor", "major", "wrong", "blurry", "reuse")
SCORED = ("ok", "minor", "major", "wrong", "blurry")  # reuse rows are AI-59 pHash fixtures, not scored here
SPLITS = ("dev", "test")
PHOTO_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
EXPECTED = {  # what settlement should do for a clear photo of each class (order total under auto_refund_limit)
    "ok": "capture_full",
    "minor": "offer_discount",
    "major": "release",
    "wrong": "release",
    "blurry": "ask_more_evidence",
}


# --- dataset -------------------------------------------------------------------------------------------


def read_labels(path: Path = LABELS) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def validate_labels(path: Path = LABELS, product_ids: set[str] | None = None) -> list[str]:
    """Problems in labels.csv (empty list = valid). Checks columns, classes, splits, files and reuse links."""
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != COLUMNS:
            return [f"header must be {','.join(COLUMNS)}, got {reader.fieldnames}"]
        rows = list(reader)
    problems, seen = [], set()
    paths = {r["path"] for r in rows}
    for i, r in enumerate(rows, start=2):
        where = f"line {i} ({r['path']})"
        if not r["path"] or r["path"] in seen:
            problems.append(f"{where}: empty or duplicate path")
        seen.add(r["path"])
        if not r["path"].startswith("photos/") or ".." in r["path"]:
            problems.append(f"{where}: path must be under photos/")
        elif not (path.parent / r["path"]).is_file():
            problems.append(f"{where}: file missing")
        if Path(r["path"]).suffix.lower() not in PHOTO_SUFFIXES:
            problems.append(f"{where}: not a photo")
        if r["true_class"] not in CLASSES:
            problems.append(f"{where}: true_class must be one of {CLASSES}")
        if r["split"] not in SPLITS:
            problems.append(f"{where}: split must be dev or test")
        if product_ids is not None and r["order_product_id"] not in product_ids:
            problems.append(f"{where}: unknown product {r['order_product_id']}")
        if (r["true_class"] == "reuse") != bool(r["reuse_of"]):
            problems.append(f"{where}: reuse_of is required for reuse rows and only for them")
        elif r["reuse_of"] and r["reuse_of"] not in paths:
            problems.append(f"{where}: reuse_of points to an unlabeled photo")
    return problems


# --- metrics (pure) ------------------------------------------------------------------------------------


def upper95(k: int, n: int) -> float | None:
    """95% upper bound for an error rate: exact 1 - 0.05**(1/n) for k = 0, Wilson score otherwise."""
    if n == 0:
        return None
    if k == 0:
        return 1 - 0.05 ** (1 / n)
    z, p = 1.959964, k / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return min(1.0, (centre + margin) / (1 + z * z / n))


def rate(k: int, n: int) -> dict:
    return {
        "k": k,
        "n": n,
        "rate": (k / n) if n else None,
        "upper95": upper95(k, n),
        "rule_of_three": 3 / n if n else None,
    }


def confusion(runs: list[dict]) -> dict[str, dict[str, int]]:
    """true_class -> action -> count, over every run. runs: [{"path", "true_class", "action"}]."""
    out: dict[str, Counter] = {}
    for r in runs:
        out.setdefault(r["true_class"], Counter())[r["action"]] += 1
    return {c: dict(sorted(v.items())) for c, v in sorted(out.items())}


def consistency(runs: list[dict]) -> dict:
    by_photo: dict[str, set[str]] = {}
    for r in runs:
        by_photo.setdefault(r["path"], set()).add(r["action"])
    stable = sum(len(a) == 1 for a in by_photo.values())
    return {"stable": stable, "photos": len(by_photo), "share": (stable / len(by_photo)) if by_photo else None}


def summarize(runs: list[dict]) -> dict:
    def count(classes: tuple[str, ...], action: str) -> dict:
        pool = [r for r in runs if r["true_class"] in classes]
        return rate(sum(r["action"] == action for r in pool), len(pool))

    return {
        "n": len(runs),
        "confusion": confusion(runs),
        "false_capture": count(("major", "wrong"), "capture_full"),
        "wrongful_release": count(("ok", "minor"), "release"),
        "minor_as_ok": count(("minor",), "capture_full"),
        "blurry_asked_more": count(("blurry",), "ask_more_evidence"),
        "as_expected": rate(sum(r["action"] == EXPECTED.get(r["true_class"]) for r in runs), len(runs)),
        "consistency": consistency(runs),
    }


# --- live runner ---------------------------------------------------------------------------------------


def _merchant_of(product_id: str) -> str:
    return {"A": "merchant_a", "B": "merchant_b", "C": "merchant_c"}[product_id.split("-")[0]]


def _order(product_id: str, product: dict, n: int):
    from daraji_backend.contracts import CheckoutClaims, CheckoutItem, Order, OrderState

    now = datetime.now(UTC)
    claims = CheckoutClaims(
        checkout_id=f"CO-EVAL-{n}",
        merchant_id=_merchant_of(product_id),
        items=[
            CheckoutItem(
                product_id=product_id, name=product["name"], category=product["category"], unit_price=product["price"]
            )
        ],
        total=product["price"],
        delivery_by=date.today() + timedelta(days=3),
        reservation_id=f"R-EVAL-{n}",
    )
    return Order(
        order_id=f"ORD-EVAL-{n}",
        mandate_id="MND-EVAL",
        state=OrderState.INSPECTING,
        merchant_id=claims.merchant_id,
        checkout_id=claims.checkout_id,
        checkout_jwt="eval",
        checkout=claims,
        total=product["price"],
        created_at=now,
        updated_at=now,
        delivered_at=now,
    )


async def run(args: argparse.Namespace) -> dict:
    from daraji_backend.agent.inspector import LLMInspector
    from daraji_backend.agent.llm import make_llm
    from daraji_backend.config import settings
    from daraji_backend.merchants.core import MerchantCore
    from daraji_backend.orchestrator.service import InvalidVerdict
    from daraji_backend.policy import settlement

    catalogs = {m: MerchantCore(m).catalog for m in ("merchant_a", "merchant_b", "merchant_c")}

    def lookup(mid: str, pid: str) -> dict | None:
        info = catalogs.get(mid, {}).get(pid)
        return info if args.reference or not info else {k: v for k, v in info.items() if k != "image"}

    inspector = LLMInspector(make_llm(settings, model=settings.vision_model), lookup, samples=args.samples)
    rows = [r for r in read_labels() if r["true_class"] in SCORED and r["split"] == args.split]
    sem = asyncio.Semaphore(args.concurrency)

    async def one(i: int, row: dict, repeat: int) -> dict:
        pid = row["order_product_id"]
        product = catalogs[_merchant_of(pid)][pid]
        order = _order(pid, product, i * 100 + repeat)
        data = (HERE / row["path"]).read_bytes()
        mime = {".png": "image/png", ".webp": "image/webp"}.get(Path(row["path"]).suffix.lower(), "image/jpeg")
        async with sem:
            try:
                verdict = await inspector.inspect(order, [(data, mime)])
                flags = list(inspector.last_meta.get("flags") or [])
            except InvalidVerdict:
                return {"path": row["path"], "true_class": row["true_class"], "action": "human_review", "invalid": True}
        action = settlement.decide(
            verdict,
            total=order.total,
            auto_refund_limit=settings.AUTO_REFUND_LIMIT,
            attempt=1,
            fraud_signals=flags,
            minor_discount_pct=settings.PARTIAL_CAPTURE_DISCOUNT_PERCENT,
            min_confidence=settings.INSPECTOR_MIN_CONFIDENCE,
        )
        return {"path": row["path"], "true_class": row["true_class"], "action": action.kind}

    runs = list(await asyncio.gather(*(one(i, r, k) for i, r in enumerate(rows) for k in range(args.repeats))))
    return {
        "model": settings.vision_model,
        "samples": args.samples,
        "reference": args.reference,
        "split": args.split,
        "repeats": args.repeats,
        "photos": len(rows),
        "invalid": sum(bool(r.get("invalid")) for r in runs),
        **summarize(runs),
        "runs": runs,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", choices=SPLITS, default="test")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--samples", type=int, default=3, help="Inspector samples per call (INSPECTOR_SAMPLES)")
    p.add_argument("--no-reference", dest="reference", action="store_false", help="AI-56 off: text-only prompt")
    p.add_argument("--concurrency", type=int, default=2, help="parallel photos (free tiers: keep it low)")
    p.add_argument("--out", type=Path, default=HERE / "results")
    args = p.parse_args(argv)
    if problems := validate_labels():
        print("labels.csv problems:\n  " + "\n  ".join(problems))
        return 2
    if not [r for r in read_labels() if r["true_class"] in SCORED and r["split"] == args.split]:
        print(f"no labeled photos in split {args.split}: add photos first (see tests/vision/PROTOCOL.md)")
        return 2
    result = asyncio.run(run(args))
    args.out.mkdir(parents=True, exist_ok=True)
    model = result["model"].replace("/", "_") or "model"
    out = args.out / f"{date.today().isoformat()}-{model}{'' if args.reference else '-noref'}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    fc = result["false_capture"]
    print(json.dumps({k: v for k, v in result.items() if k != "runs"}, ensure_ascii=False, indent=1))
    print(f"\nfalse capture {fc['k']}/{fc['n']} (95% upper bound {fc['upper95'] or 0:.0%}) -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
