"""D04: a state change is never committed without its audit entry."""

from __future__ import annotations

import pytest

from daraji_backend.contracts import OrderState as S


async def test_state_change_rolls_back_when_audit_write_fails(h, monkeypatch):
    order = await h.held()
    assert order.state == S.HELD

    def audit_down(*_a, **_k):
        raise RuntimeError("audit down")

    monkeypatch.setattr(h.service.audit, "append", audit_down)
    with pytest.raises(RuntimeError, match="audit down"):
        h.service._move(order, S.INSPECTING, "test", "photo uploaded")
    assert h.service.db.get_order(order.order_id).state == S.HELD
