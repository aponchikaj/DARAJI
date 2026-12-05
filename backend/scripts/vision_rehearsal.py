"""AI-08: send real photos to the Groq vision model (the Inspector's backup) and check the verdicts.

    cd backend
    uv run python -m scripts.vision_rehearsal ok.jpg=ok broken.jpg=major wrong.jpg=mismatch
    uv run python -m scripts.vision_rehearsal photo.jpg --product A-102 --samples 2

Each argument is PATH or PATH=EXPECT, EXPECT one of: ok (match + none), minor, major, mismatch, unclear.
The call goes through GroqLLM.json_from_images with the Inspector's own SYSTEM prompt and VERDICT_SCHEMA
(strict json_schema, first 3 images only), and the answer is validated as a Verdict exactly like
LLMInspector._one (visible_text popped first). Needs GROQ_API_KEY in backend/.env.local; never prints it.
Exit 0 only when every answer is a valid Verdict and matches its EXPECT. If the backup fails here, set
LLM_VISION_FALLBACK=false: a backup verdict then goes to a human instead of being trusted.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

from pydantic import ValidationError

from daraji_backend.agent.inspector import SYSTEM, VERDICT_SCHEMA, text_hits
from daraji_backend.agent.llm import GroqLLM, LLMError
from daraji_backend.config import settings
from daraji_backend.contracts import Verdict
from daraji_backend.merchants.core import MerchantCore

EXPECT = {
    "ok": lambda v: v.product_match == "match" and v.damage == "none" and v.evidence_quality == "clear",
    "minor": lambda v: v.damage == "minor",
    "major": lambda v: v.damage == "major",
    "mismatch": lambda v: v.product_match == "mismatch",
    "unclear": lambda v: v.evidence_quality == "unclear",
}
MIME = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def parse(arg: str) -> tuple[Path, str | None]:
    path, _, expect = arg.partition("=")
    if expect and expect not in EXPECT:
        raise SystemExit(f"unknown expectation {expect!r}: use one of {', '.join(EXPECT)}")
    p = Path(path)
    if not p.is_file() or p.suffix.lower() not in MIME:
        raise SystemExit(f"{path}: not a jpg/png/webp file")
    return p, expect or None


def prompt_for(product_id: str) -> str:
    merchant = {"A": "merchant_a", "B": "merchant_b", "C": "merchant_c"}[product_id.split("-")[0]]
    p = MerchantCore(merchant).catalog[product_id]
    return (
        f"შეკვეთა ORD-REHEARSAL: {p['name']} (product_id {product_id}), რაოდენობა 1."
        f" მოდელი: {p.get('model', '?')}, ფერი: {p.get('color', '?')}. შეაფასე ფოტოები."
    )


async def main(args: argparse.Namespace) -> int:
    if not settings.GROQ_API_KEY:
        print("GROQ_API_KEY is empty: put it in backend/.env.local")
        return 2
    groq = GroqLLM(
        model=settings.groq_model,
        api_key=settings.GROQ_API_KEY,
        temperature=settings.LLM_TEMPERATURE,
        timeout=settings.LLM_CALL_TIMEOUT_S,
        vision_model=settings.groq_vision_model,
        json_model=settings.groq_classifier_model,
    )
    prompt = prompt_for(args.product)
    print(f"Groq vision model: {groq.vision_model}  product: {args.product}  samples: {args.samples}")
    ok = True
    for path, expect in map(parse, args.photos):
        for i in range(args.samples):
            t0 = time.perf_counter()
            try:
                data = await groq.json_from_images(
                    system=SYSTEM,
                    prompt=prompt,
                    images=[(path.read_bytes(), MIME[path.suffix.lower()])],
                    schema=VERDICT_SCHEMA,
                )
                texts = data.pop("visible_text", [])
                data["confidence"] = min(max(float(data.get("confidence", 0)), 0.0), 1.0)
                v = Verdict.model_validate(data)
            except (LLMError, ValidationError, ValueError, TypeError) as exc:
                ok = False
                print(f"FAIL {path.name} #{i + 1}: {type(exc).__name__}: {str(exc)[:200]}")
                continue
            good = expect is None or EXPECT[expect](v)
            ok &= good
            hits = text_hits(texts if isinstance(texts, list) else [])
            print(
                f"{'ok  ' if good else 'MISS'} {path.name} #{i + 1} [{time.perf_counter() - t0:.1f}s] "
                f"{v.product_match}/{v.damage}/{v.evidence_quality} conf={v.confidence:.2f}"
                f"{f' expect={expect}' if expect else ''}{f' text_hits={hits}' if hits else ''}"
            )
    print("\nrehearsal passed" if ok else "\nrehearsal failed: consider LLM_VISION_FALLBACK=false")
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photos", nargs="+", help="PATH or PATH=EXPECT (ok|minor|major|mismatch|unclear)")
    parser.add_argument("--product", default="A-101", help="catalog product the photo is judged against")
    parser.add_argument("--samples", type=int, default=1, help="calls per photo (consistency check)")
    sys.exit(asyncio.run(main(parser.parse_args())))
