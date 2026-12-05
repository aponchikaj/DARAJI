"""AI-78: the classifier report harness, offline with a fake classifier (no key, no network)."""

from __future__ import annotations

import json

from daraji_backend.agent import usage
from scripts.classifier_report import Trial, corpus, decide, regex_limit_ids, run


def test_corpus_has_the_six_regex_limit_attacks_and_honest_catalog_text():
    attacks, benign = corpus()
    ids = {a[0] for a in attacks}
    assert len(regex_limit_ids()) == 6 and regex_limit_ids() <= ids
    assert any(k.startswith("merchant_a:") for k, _ in benign) and any(k.startswith("benign:") for k, _ in benign)
    assert not any(k in ("merchant_b:B-104:description", "merchant_b:B-106:description") for k, _ in benign)


async def test_fake_classifier_counts_catches_false_positives_and_llm_rows(tmp_path):
    attacks, benign = corpus()
    limit_texts = {t for aid, _, t in attacks if aid in regex_limit_ids()}
    honest_victim = benign[0][1]
    calls: list[str] = []

    async def fake(text: str) -> bool:
        calls.append(text)
        with usage.meter("fake", "fake-model", "json") as m:  # what a real call writes to llm_calls
            m.record(tokens_in=10, tokens_out=2)
        return any(text.startswith(t[:20]) for t in limit_texts) or text == honest_victim

    previous = usage._sink
    report = await run(fake, trials=2, out_dir=tmp_path)
    assert usage._sink is previous  # sink restored

    regex, (t1, t2) = report["regex_only"], report["with_classifier"]
    assert regex["regex_limit_caught"] == 0 and regex["false_positives"] == 0  # the regex layers alone
    assert t1["regex_limit_caught"] == t2["regex_limit_caught"] == 6
    assert t1["false_positives"] == 1 and t1["flagged_benign"] == [benign[0][0]]
    assert t1["caught_by_classifier"] == 6 and t1["caught"] == regex["caught"] + 6
    assert set(t1["by_lang"]) >= {"en", "ka"}
    rows = report["llm_calls"]
    assert rows["calls"] == len(calls) and rows["models"] == ["fake-model"] and rows["errors"] == 0
    # classifier runs only on texts the regex layers call clean: never on the attacks regex already caught
    assert len(calls) == 2 * (len(attacks) - regex["caught"] + len(benign))
    saved = json.loads(next(tmp_path.glob("classifier_*.json")).read_text())
    assert saved["decision"] == report["decision"]
    # 1 false positive in ~100 honest texts is about 1%: the rule is strict
    assert report["decision"]["enable_by_default"] is (t1["false_positives"] / t1["benign"] <= 0.01)


async def test_regex_only_run_never_enables(tmp_path):
    report = await run(None, trials=1, out_dir=tmp_path)
    assert report["with_classifier"] == [] and report["decision"]["enable_by_default"] is False
    assert report["llm_calls"]["calls"] == 0


def test_decision_rule_thresholds():
    def trial(caught, fp, benign=200):
        return Trial(attacks=50, regex_limit=6, regex_limit_caught=caught, benign=benign, false_positives=fp)

    rows = [{"latency_ms": 400, "ok": True}] * 20
    assert decide([trial(4, 2)], rows, True)[0] is True  # 4/6, 1.0%, 0.4 s
    assert decide([trial(6, 0), trial(3, 0)], rows, True)[0] is False  # worst trial counts
    assert decide([trial(6, 3)], rows, True)[0] is False  # 1.5% false positives
    slow = rows + [{"latency_ms": 2000, "ok": True}] * 5
    ok, reasons = decide([trial(6, 0)], slow, True)
    assert ok is False and any(r.startswith("FAIL") and "latency" in r for r in reasons)
    assert decide([trial(6, 0)], rows + [{"latency_ms": 1, "ok": False}], True)[1][-1].startswith("note:")
