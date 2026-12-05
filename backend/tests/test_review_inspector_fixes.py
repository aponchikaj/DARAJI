"""Review (Inspector + photo handling): one regression test per finding; each failed before its fix."""

from __future__ import annotations

import io
import threading

import pytest
from PIL import Image, ImageFile

from daraji_backend.agent import inspector as insp_mod
from daraji_backend.agent.inspector import LLMInspector, is_fine
from daraji_backend.agent.llm import _LAST_CALL, GROQ_MAX_IMAGES
from daraji_backend.contracts import OrderState as S
from daraji_backend.contracts import SettlementAction, Verdict
from daraji_backend.orchestrator import photos as pc
from daraji_backend.orchestrator.service import InvalidVerdict, ServiceError
from daraji_backend.payments.tbc import TbcError
from tests.test_inspector_agreement import OK, _order

OK_VERDICT = Verdict(**OK)


def gradient_png(size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.linear_gradient("L").resize(size).convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def actions(h, order_id):
    return [e["action"] for e in h.service.audit.entries(order_id)]


async def delivered(h):
    order = await h.held()
    await h.service.demo_deliver(order.order_id)
    return order


class FakeLLM:
    def __init__(self, answer, provider="fake"):
        self.answer, self.provider, self.model = answer, provider, "m"

    async def json_from_images(self, **_):
        _LAST_CALL.set((self.provider, self.model))
        return self.answer() if callable(self.answer) else dict(self.answer, findings_ka=[], missing_evidence_ka=[])


# --- R1: an Inspector crash (not InvalidVerdict) left the order in INSPECTING with no decision ------------------


class CrashingInspector:
    async def inspect(self, order, photos):
        raise RuntimeError("provider SDK blew up")


async def test_r1_inspector_crash_goes_to_human_review_not_stuck(h):
    order = await delivered(h)
    h.service.inspector = CrashingInspector()
    res = await h.service.submit_photos(order.order_id, [(b"JPEG DARAJI:ok", "image/jpeg")])
    assert res["verdict"] is None and res["action"].kind == "human_review"
    assert h.service.db.get_order(order.order_id).state == S.HUMAN_REVIEW
    assert actions(h, order.order_id).count("verdict_invalid") == 2  # one retry, both audited


async def test_r1_non_object_json_is_an_invalid_verdict():
    insp = LLMInspector(FakeLLM(lambda: ["not", "an", "object"]), samples=1)
    with pytest.raises(InvalidVerdict):
        await insp.inspect(_order(), [(b"x", "image/jpeg")])


# --- R2: Groq keeps only the first 3 images; a "fine" on photos it never saw must not capture -----------------


async def test_r2_groq_cannot_call_unseen_photos_fine():
    photos = [(b"p%d" % i, "image/jpeg") for i in range(GROQ_MAX_IMAGES + 1)]
    insp = LLMInspector(FakeLLM(OK, provider="groq"), samples=1)
    verdict = await insp.inspect(_order(), photos)
    assert not is_fine(verdict) and verdict.evidence_quality == "unclear"
    assert insp.last_meta["unseen_images"] == 1


async def test_r2_groq_within_its_cap_still_fine():
    insp = LLMInspector(FakeLLM(OK, provider="groq"), samples=1)
    verdict = await insp.inspect(_order(), [(b"p", "image/jpeg")] * GROQ_MAX_IMAGES)
    assert is_fine(verdict)


# --- R3: second opinion: any failure (also building the model) is "does not agree"; never a crash ------------


class Boom:
    provider, model = "second", "s"

    async def json_from_images(self, **_):
        raise RuntimeError("second model transport error")


async def test_r3_second_opinion_crash_fails_closed():
    insp = LLMInspector(FakeLLM(OK), samples=1, second=Boom(), limit_of=lambda o: 0)
    verdict = await insp.inspect(_order(), [(b"x", "image/jpeg")])
    assert not is_fine(verdict)
    assert insp.last_meta["second"]["verdict"] == "error"


async def test_r3_second_model_not_built_below_the_limit(monkeypatch):
    def no_key(*a, **k):
        raise RuntimeError("no key for the second model")

    monkeypatch.setattr(insp_mod, "make_llm", no_key)
    insp = LLMInspector(FakeLLM(OK), samples=1, second_model="other-model", limit_of=lambda o: 10**9)
    assert is_fine(await insp.inspect(_order(), [(b"x", "image/jpeg")]))


async def test_r3_second_model_build_failure_above_the_limit_fails_closed(monkeypatch):
    def no_key(*a, **k):
        raise RuntimeError("no key for the second model")

    monkeypatch.setattr(insp_mod, "make_llm", no_key)
    insp = LLMInspector(FakeLLM(OK), samples=1, second_model="other-model", limit_of=lambda o: 0)
    assert not is_fine(await insp.inspect(_order(), [(b"x", "image/jpeg")]))


# --- R4: image checks blocked the event loop: PNG EXIF decoded every pixel, store/hash ran on the loop -----


def test_r4_exif_read_never_decodes_pixels(monkeypatch):
    loads = []
    real = ImageFile.ImageFile.load
    monkeypatch.setattr(ImageFile.ImageFile, "load", lambda self: loads.append(1) or real(self))
    assert pc.exif_time(gradient_png((400, 300))) is None
    assert loads == []
    buf = io.BytesIO()
    e = Image.Exif()
    e[0x0132] = "2026:11:20 10:00:00"
    Image.new("RGB", (8, 8), "red").save(buf, "JPEG", exif=e)
    assert pc.exif_time(buf.getvalue()).isoformat() == "2026-11-20T10:00:00"  # JPEG EXIF still read
    assert loads == []


def test_r4_dhash_refuses_images_over_the_pixel_cap(monkeypatch):
    # Pillow only raises above 2x MAX_IMAGE_PIXELS; between 1x and 2x it decodes everything (warning only)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10_000)
    assert pc.dhash(gradient_png((150, 100))) is None  # 15,000 px: over the cap


async def test_r4_store_and_checks_run_off_the_event_loop(h):
    order = await delivered(h)
    loop_thread = threading.current_thread()
    seen = []
    real = h.service.photo_store

    class Spy:
        def save(self, *a):
            seen.append(threading.current_thread())
            return real.save(*a)

        def read(self, path):
            return real.read(path)

    h.service.photo_store = Spy()
    await h.service.submit_photos(order.order_id, [(b"JPEG DARAJI:ok", "image/jpeg")])
    assert seen and all(t is not loop_thread for t in seen)


# --- R5: the declared content type was trusted: a PNG sent as image/jpeg reached the vision API mislabeled -----


class RecordingInspector:
    def __init__(self):
        self.photos = None

    async def inspect(self, order, photos):
        self.photos = photos
        return OK_VERDICT


async def test_r5_media_type_is_sniffed_from_the_bytes(h):
    order = await delivered(h)
    h.service.inspector = rec = RecordingInspector()
    await h.service.submit_photos(order.order_id, [(gradient_png(), "image/jpeg")])
    assert rec.photos[0][1] == "image/png"
    assert h.service.db.photos(order.order_id)[0]["path"].endswith(".png")


async def test_r5_demo_marker_bytes_keep_their_declared_type(h):
    order = await delivered(h)
    h.service.inspector = rec = RecordingInspector()
    await h.service.submit_photos(order.order_id, [(b"JPEG DARAJI:ok", "image/jpeg")])
    assert rec.photos[0] == (b"JPEG DARAJI:ok", "image/jpeg")


# --- R6: a refund (no-preAuth path) must never run on an order whose hold was a real preAuth ------------------


async def test_r6_lost_partial_completion_is_not_refunded_a_second_time(h):
    order = await delivered(h)
    await h.photo(order.order_id, "minor")
    o = h.service.db.get_order(order.order_id)
    assert o.pending_offer is not None
    tbc = h.service.gateway._tbc
    real_complete, real_get = tbc.complete, tbc.get_payment

    async def complete_then_drop(pay_id, amount):
        await real_complete(pay_id, amount)  # TBC completed the reduced amount...
        raise TbcError(0, {"title": "network error"})  # ...the answer was lost

    async def get_without_amounts(pay_id):
        p = await real_get(pay_id)
        p.confirmed_amount, p.returned_amount = None, None  # a status read that omits the amounts
        return p

    tbc.complete, tbc.get_payment = complete_then_drop, get_without_amounts
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, True)
    assert h.service.db.get_order(o.order_id).tbc_status == "Succeeded"  # looks like "charged up front" now

    refunds = []
    real_cancel = tbc.cancel

    async def spy_cancel(pay_id, amount=None):
        refunds.append(amount)
        return await real_cancel(pay_id, amount)

    tbc.complete, tbc.cancel = real_complete, spy_cancel
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, True)  # accepted again
    assert refunds == []  # no second discount on top of the reduced completion
    p = await h.tbc_status(o.pay_id)
    assert p["confirmedAmount"] == pytest.approx(o.pending_offer)


# --- R7: a pending offer survived a release; answering it afterwards crashed with InvalidTransition ----------


async def test_r7_offer_cannot_be_answered_after_release(h):
    order = await delivered(h)
    await h.photo(order.order_id, "minor")
    o = h.service.db.get_order(order.order_id)
    async with h.service._lock:
        await h.service._execute(o, SettlementAction(kind="release", reasons_ka=["demo reset"]), "demo_reset")
    assert h.service.db.get_order(o.order_id).pending_offer is None
    with pytest.raises(ServiceError):
        await h.service.answer_offer(o.order_id, False)
    assert h.service.db.get_order(o.order_id).state == S.RELEASED


# --- R8: a human partial amount was sent to TBC unrounded -----------------------------------------------------


async def human_review_order(h):
    order = await delivered(h)
    await h.photo(order.order_id, "minor")
    await h.service.answer_offer(order.order_id, False)
    o = h.service.db.get_order(order.order_id)
    assert o.state == S.HUMAN_REVIEW
    return o


async def test_r8_partial_amount_is_rounded_to_tetri(h):
    o = await human_review_order(h)
    sent = []
    tbc = h.service.gateway._tbc
    real = tbc.complete

    async def spy(pay_id, amount):
        sent.append(amount)
        return await real(pay_id, amount)

    tbc.complete = spy
    final = await h.service.human_decision(o.order_id, "capture_partial", 50.123)
    assert sent == [50.12] and final.state == S.PARTIAL_CAPTURED


async def test_r8_amount_that_rounds_to_the_total_is_refused(h):
    o = await human_review_order(h)
    with pytest.raises(ServiceError):
        await h.service.human_decision(o.order_id, "capture_partial", o.total - 0.001)
    assert h.service.db.get_order(o.order_id).state == S.HUMAN_REVIEW
