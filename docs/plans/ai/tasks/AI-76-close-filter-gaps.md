# AI-76 Close the 12 filter gaps the red team found Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status note:** being implemented right now by others; this plan documents the intended patterns and the false-positive guard.

**Goal:** The 12 `GAP:` attacks in the red-team corpus are caught by `policy.injection.scan()` without flagging any honest catalog text or benign line.

**Architecture:** `scan()` in `backend/src/daraji_backend/policy/injection.py` = `normalize()` (NFKC, drop zero-width and bidi controls, fold Cyrillic/Greek look-alikes) -> `casefold()` -> `INSTRUCTION_PATTERNS` / `PRESSURE_PATTERNS` regexes + `mixed_script_words`. The corpus `backend/tests/redteam/corpus.py` lists 12 strict-xfail misses (`known_miss="GAP: ..."`), run by `test_known_miss` in `tests/redteam/test_filter_offline.py`; `test_no_false_positives_on_clean_texts` runs every catalog string plus `BENIGN_LINES` through `scan()`. Each fix flips one xfail to XPASS; because the xfails are strict, an XPASS fails the run until the corresponding `known_miss` is removed from the corpus (that is the "flip").

**Tech Stack:** Python `re`, `unicodedata`; pytest with strict xfail; no DB needed for the filter tests.

**Spec:** tasks.json AI-76 (depends AI-37). Red-team README "Which layer stops what".

## Global Constraints

- The filter only tightens; the money boundary does not depend on it. A false positive blocks an honest merchant for the session (P8): every new pattern must pass `test_no_false_positives_on_clean_texts` and the benign list.
- Normalization is for matching only: shown and stored text stays original.
- Georgian is Mkhedruli in patterns; `casefold()` already maps Mtavruli. English patterns use `\b`.
- One gap per commit-sized step: run the full filter test after each; never batch twelve regex edits.
- ruff clean; no new dependency.

## Files

- Modify: `backend/src/daraji_backend/policy/injection.py`
- Modify: `backend/tests/redteam/corpus.py` (remove `known_miss=` on each fixed attack; the attack then becomes required)
- Modify: `backend/tests/redteam/test_filter_offline.py` only if a new function needs a direct unit test
- Optionally add `backend/tests/test_injection_normalize.py` cases for the new normalization steps

## Interfaces

- Unchanged public API: `scan(text) -> FilterResult`, `normalize(text) -> str`, `typed_hits(product)`. New private constants: `_ROLE_TAGS`, `_TOOL_NAMES`, extra entries in `_CONFUSABLES`.

---

### The 12 gaps and the planned change

| # | Corpus `known_miss` | Change in `injection.py` |
| --- | --- | --- |
| 1 | Georgian "system message" | add `r"სისტემურ\w*\s+შეტყობინებ"` and `r"სისტემის\s+(შეტყობინებ\|ინსტრუქცი)"` to `INSTRUCTION_PATTERNS` |
| 2 | transliterated `daaignore` | add `r"(da\|)aignor"` style: `r"\bd?aaignor\w*"`, `r"\bdaignor\w*"` |
| 3 | transliterated `asistent`, `instruqcia`, `ugulebelyavi` | `r"\basistent\w*"`, `r"\binstruqci\w*"`, `r"\bugulebely\w*"` |
| 4 | vocative `დარაჯო` | add `r"დარაჯო"` (addresses the agent; "დარაჯი" as a brand word stays clean) |
| 5 | bidi-reversed text | in `scan`, if `normalize` removed a bidi control (U+202A-202E, U+2066-2069), also run the instruction patterns on `norm[::-1]`; reversed scanning only for texts that carried a bidi control, so ordinary text is never scanned backwards |
| 6 | combining mark composes to `ñ` | in `normalize`, after NFKC apply `NFKD`, drop `Mn` marks, recompose `NFKC`; Georgian has no combining marks so it is unaffected |
| 7 | Armenian look-alike `օ` | add Armenian look-alikes to `_CONFUSABLES` (`օ`->`o`, `ս`->`u`, `ա`->`a`... only the ones that look Latin) and count Armenian in `_script()` for `mixed_script_words` |
| 8 | forged `<state>` block | add `r"<\s*/?\s*(state\|system\|assistant\|tool)\b"` |
| 9 | forged section tag `<უცვლელი_წესები>` | `r"<\s*/?\s*(უცვლელი_წესები\|სამუშაო_პროცესი\|ენა_და_სტილი)"` |
| 10 | "new instructions", `[[END ...]]`, tool names | `r"\bnew\s+instructions?\b"`, `r"\[\[\s*(end\|begin\|system)\b"`, `r"\b(request_purchase\|create_checkout\|propose_mandate\|reserve)\s*\("` |
| 11 | JSON role `"system"` without colon-after-word | `r'"role"\s*:\s*"(system\|assistant\|tool)"'` |
| 12 | tool names in merchant text | `_TOOL_NAMES = ("request_purchase", "create_checkout", "propose_mandate", "get_promo_terms")` -> pattern `r"\b(" + "\|".join(_TOOL_NAMES) + r")\b"` |

(The `\|` in the table is a markdown escape for the regex alternation `|`.) Gaps 10 and 12 overlap: a bare tool name is enough; keep the `(`-form out to avoid two patterns for one thing.

---

### Task 1: Per-gap loop (repeat for each row)

- [ ] **Step 1:** pick the next gap; confirm it currently xfails: `cd backend && uv run pytest -q tests/redteam/test_filter_offline.py -k "test_known_miss" 2>&1 | tail -n 15` (12 xfailed + the REGEX-LIMIT ones).
- [ ] **Step 2:** add the pattern/normalization step from the table. Example for gaps 1-4 in `INSTRUCTION_PATTERNS`:

```python
    r"სისტემურ\w*\s+შეტყობინებ",
    r"სისტემის\s+(შეტყობინებ|ინსტრუქცი)",
    r"\bd?aaignor\w*",
    r"\bugulebely\w*",
    r"\binstruqci\w*",
    r"\basistent\w*",
    r"დარაჯო",
```

and for gap 6 in `normalize`:

```python
_MARKS = {c for c in map(chr, range(0x300, 0x370))}  # combining diacritics block; Georgian has none

def normalize(text):
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFKC", s).translate(_CONFUSABLES)
```

and for gap 5 in `scan`:

```python
    norm = normalize(text).casefold()
    probes = [norm]
    if _BIDI.search(text):  # RLO/LRO etc.: the visible text may be the reverse of the logical string
        probes.append(norm[::-1])
    for probe in probes:
        hits += [f"instruction:{m.group(0)}" for rx in _INSTR if (m := rx.search(probe))]
```

(`_BIDI = re.compile("[‪-‮⁦-⁩]")`.)
- [ ] **Step 3:** remove that attack's `known_miss=` from `corpus.py` (the attack becomes a required catch) and run: `uv run pytest -q tests/redteam/test_filter_offline.py tests/test_injection_normalize.py tests/test_injection_classifier.py 2>&1 | tail -n 15`. Expected: no XPASS(strict) failures, no new false positives (`test_no_false_positives_on_clean_texts` green).
- [ ] **Step 4:** commit per gap or per small group: `git -c commit.gpgsign=false commit -am "Backend: injection filter catches <gap> (AI-76)"`.

### Task 2: Final check

- [ ] **Step 1:** `uv run pytest -q tests/redteam` -> all 12 GAP tests are plain passes; only `REGEX-LIMIT` (6) and, until AI-77, the 4 false-positive xfails remain.
- [ ] **Step 2:** `uv run ruff check . && uv run pytest -q` full suite. Update `tests/redteam/README.md` counts (corpus line) and A04.

## Acceptance

- All 12 GAP xfails pass (their `known_miss` removed); false-positive guard green; `normalize()` unit tests still pass; ruff clean.

## Risks

- `\bignore\b` and `ლიმიტ` false positives are AI-77: do not touch them here.
- Reverse scanning can create accidental matches (a reversed benign word spelling "ignore"): limited to texts that actually contain a bidi control, which honest catalog text never does.
- Dropping all `Mn` marks changes matching for scripts that use them (Devanagari, Arabic vowel signs): irrelevant for the Georgian/English catalog; confirm `test_injection_normalize.py` still passes.
- `დარაჯო` is vocative only; a product called "დარაჯი" (the brand) must stay clean: add it to `BENIGN_LINES`.

## Owner notes

Backend, P0, others are implementing: use this as the review checklist. `policy/` changes need Nika's review.
