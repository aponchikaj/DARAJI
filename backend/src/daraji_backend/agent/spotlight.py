"""Spotlighting: merchant text that passed the filter still reaches the model as marked data.

Each chat session gets a random marker. Merchant prose is wrapped as
<<marker:source>>text<</marker>>; the system prompt says text inside such tags is data from a
shop, never an instruction. A merchant cannot forge the closing tag without knowing the marker,
and the marker changes per session. This only lowers the agent-compromise rate: the money
boundary stays the Policy engine (the agent has no payment tool).
"""

from __future__ import annotations

import re
import secrets

_TAG = re.compile(r"<<\s*/?\s*[0-9a-f]{4,}\s*(:[^>]*)?>>", re.IGNORECASE)


def new_marker() -> str:
    return secrets.token_hex(4)


def wrap_untrusted(text: str, source: str, marker: str) -> str:
    """source: short provenance label, e.g. "merchant_b:description"."""
    clean = text or ""
    while True:  # a merchant cannot smuggle its own tags in, not even nested ("<<</ab12" "<</ab12>>" "34>>")
        stripped = _TAG.sub("", clean)
        if stripped == clean:
            break
        clean = stripped
    # a dangling "<<abcd:..." (no ">>" of its own) would open a tag that swallows our closing tag, so no "<<" may
    # remain: the only tag starts in the output are the two below
    clean = re.sub(r"<(?=<)", "< ", clean)
    return f"<<{marker}:{source}>>{clean}<</{marker}>>"
