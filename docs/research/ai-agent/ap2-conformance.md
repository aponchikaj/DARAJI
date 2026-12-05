# AP2 conformance: real / imitated / absent

DARAJI imitates AP2 (v0.2 vocabulary) with plain ES256 JWTs. Facts from `03-agent-security-and-agentic-payments.md` section 5 and `backend/src/daraji_backend/ap2/`.

| AP2 element | DARAJI | Status | Where |
| --- | --- | --- | --- |
| Open / intent mandate (user constraints before the cart exists) | JWT signed by the user key; max amount, category, deadline; `cnf` binds the agent key | Imitated | `mandates.sign_open_mandate` |
| Cart / checkout mandate signed by the merchant | Merchant-signed checkout JWT (ES256, 15 min exp); agent then signs a closed checkout mandate carrying `checkout_hash` and `open_mandate_hash` | Imitated | `merchants/core.py`, `sign_checkout_mandate` |
| Payment mandate | Closed mandate signed by the agent key: amount, currency, payee, `checkout_hash` | Imitated | `sign_payment_mandate` |
| Human-present vs human-not-present | `mode` is `human_present` when the order went through NEEDS_APPROVAL and a human approved, else `human_not_present` | Imitated (needs the gateway.py call-site change to take effect) | `sign_payment_mandate(human_present=...)` |
| SD-JWT VC format, selective disclosure | Plain ES256 JWT, no disclosures | Absent | n/a |
| Verifiable credentials, DIDs, credential-provider role | None; keys are local PEM files named by role (`kid`) | Absent | `ap2/keys.py` |
| Whether AP2 v0.2 mandates are SD-JWT VCs | Could not be confirmed from fetched pages | (unverified) | research doc section 5 |
| Receipts | Payment receipt JWT signed by the `payments` adapter key, referencing the sha256 of the payment mandate | Imitated | `sign_receipt` |
| Replay protection | Unique `jti` on every JWT; in-memory single-use registry for payment mandates (`consume_payment_mandate`); lost on restart; no revocation of the open mandate | Imitated (in-memory) | `JtiRegistry` |
| `checkout_hash` in TBC `extra` | First 12 hex chars of sha256(checkout JWT) in `extra` ("AP2 xxxxxxxxxxxx") | Real (TBC field, our own binding scheme) | `extra_field` |
| Evidence bundle verification | `verify_bundle` re-checks every signature, hash links, amount vs checkout, payee, receipts; legacy tokens without `jti` are verified and listed under `warnings` (key present only when non-empty); read-only, does not consume jti | Imitated | `ap2/bundle.py` |
