"""Component proofs for the S2/S5/S6 UAT re-verify router/load-guard fixes."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from portal.platform.inference.router import tools
from portal.platform.inference.router.tool_repeat import (
    REQUIRED_TOOL_REQUEST,
    ToolRepeatGuard,
    pin_owed_document,
)


def _tool(name: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": "", "parameters": {}}}


def _user(text: str) -> list[dict]:
    return [{"role": "user", "content": text}]


class TestPinOwedDocument:
    def test_absent_owed_tool_never_named(self):
        offered = [_tool("cad_build")]
        body = {"tool_choice": "required", "tools": offered}
        pin_owed_document(body, offered, ("cad_finalize",))
        assert body["tool_choice"] == "required"
        assert body["tools"] == offered

    def test_present_owed_tool_pinned_and_narrowed(self):
        body = {"tool_choice": "required"}
        offered = [_tool("cad_build"), _tool("cad_finalize")]
        pin_owed_document(body, offered, ("cad_finalize",))
        assert body["tool_choice"] == {
            "type": "function",
            "function": {"name": "cad_finalize"},
        }
        assert [t["function"]["name"] for t in body["tools"]] == ["cad_finalize"]

    def test_empty_pending_is_noop(self):
        body = {"tool_choice": "auto"}
        pin_owed_document(body, [_tool("cad_build")], ())
        assert body == {"tool_choice": "auto"}


class TestCadPendingDelivery:
    def test_named_build_export_does_not_owe_finalize(self):
        msgs = _user('Use ONE cad_build call with export=["stl","obj","png"] to model a heatsink.')
        assert (
            tools.cad_pending_delivery(msgs, {"cad_build", "cad_finalize"}, "auto-coding::cad")
            == ()
        )

    def test_delivery_without_named_build_owes_finalize(self):
        msgs = _user("Model a bracket and deliver the STL file.")
        assert tools.cad_pending_delivery(
            msgs, {"cad_build", "cad_finalize"}, "auto-coding::cad"
        ) == ("cad_finalize",)

    def test_explicit_finalize_still_owed(self):
        msgs = _user(
            "Use cad_build to create a cube as an STL, then use cad_finalize to finish it."
        )
        assert tools.cad_pending_delivery(
            msgs, {"cad_build", "cad_finalize"}, "auto-coding::cad"
        ) == ("cad_finalize",)

    def test_convert_turn_not_owed(self):
        msgs = _user("Convert the delivered STL file to OBJ.")
        assert (
            tools.cad_pending_delivery(msgs, {"cad_build", "cad_finalize"}, "auto-coding::cad")
            == ()
        )

    def test_non_cad_workspace_not_owed(self):
        msgs = _user("Export the STL.")
        assert tools.cad_pending_delivery(msgs, {"cad_build", "cad_finalize"}, "auto-coding") == ()


class TestAttachOfferOwedCad:
    @pytest.mark.asyncio
    async def test_owed_finalize_added_to_narrowed_offer(self, monkeypatch):
        from portal.platform.inference import tool_registry as reg

        names = ["cad_build", "cad_measure", "cad_finalize"]

        async def _refresh(*a, **k):
            return 0

        monkeypatch.setattr(reg.tool_registry, "refresh", _refresh)
        monkeypatch.setattr(
            reg.tool_registry,
            "get_openai_tools",
            lambda ns: [_tool(n) for n in ns],
        )
        monkeypatch.setattr(reg.tool_registry, "list_tool_names", lambda: names)
        body = {
            "messages": _user("Use cad_measure to check my bracket and deliver the STL."),
            "tool_choice": "auto",
        }
        ok = await tools.attach_workspace_tools(
            body,
            names,
            None,
            "auto-coding::cad",
            "auto-coding",
            None,
            select_required_fn=tools._select_explicit_required_tools,
            log_prefix="test",
        )
        assert ok
        offered = {t["function"]["name"] for t in body["tools"]}
        assert "cad_finalize" in offered

    @pytest.mark.asyncio
    async def test_client_named_choice_absent_from_tools_sanitized(self, monkeypatch):
        from portal.platform.inference import tool_registry as reg

        async def _refresh(*a, **k):
            return 0

        monkeypatch.setattr(reg.tool_registry, "refresh", _refresh)
        monkeypatch.setattr(
            reg.tool_registry, "get_openai_tools", lambda ns: [_tool(n) for n in ns]
        )
        monkeypatch.setattr(reg.tool_registry, "list_tool_names", lambda: ["cad_build"])
        body = {
            "messages": _user("hello"),
            "tool_choice": {"type": "function", "function": {"name": "cad_finalize"}},
        }
        await tools.attach_workspace_tools(
            body,
            ["cad_build"],
            None,
            "auto-coding",
            "auto-coding",
            None,
            select_required_fn=tools._select_explicit_required_tools,
            log_prefix="test",
        )
        assert body["tool_choice"] == "required"


class TestNoAnswerRetry:
    def _turn(self):
        return SimpleNamespace(
            pending_documents=(),
            repeat_guard=ToolRepeatGuard(),
            current_body={"messages": _user("state your role"), "tools": [_tool("recall")]},
            workspace_id="auto-research",
            hop=1,
            require_tool=False,
            offered_tools=[_tool("recall")],
        )

    def test_reasoning_only_hop_gets_one_retry(self):
        from portal.platform.inference.router import streaming

        turn = self._turn()
        hop = SimpleNamespace(
            held_frames=[], finish_reason="length", tool_calls_buf=[], content_emitted=False
        )
        retry, held = streaming._maybe_retry_ungrounded_answer(turn, hop)
        assert retry is True
        assert held == []
        assert turn.repeat_guard.required_retried is True
        assert turn.current_body["messages"][-1] == REQUIRED_TOOL_REQUEST

    def test_no_held_frames_no_retry(self):
        from portal.platform.inference.router import streaming

        turn = self._turn()
        hop = SimpleNamespace(
            held_frames=None, finish_reason="stop", tool_calls_buf=[], content_emitted=False
        )
        retry, held = streaming._maybe_retry_ungrounded_answer(turn, hop)
        assert retry is False
        assert held == []

    def test_token_limited_answer_still_not_retried(self):
        from portal.platform.inference.router import streaming

        turn = self._turn()
        hop = SimpleNamespace(
            held_frames=[], finish_reason="length", tool_calls_buf=[], content_emitted=True
        )
        retry, held = streaming._maybe_retry_ungrounded_answer(turn, hop)
        assert retry is False


class TestOmlxHeadroomSettle:
    def _guard(self, monkeypatch, readings):
        from portal.platform.inference import load_guard

        monkeypatch.setattr(load_guard, "_OMLX_SETTLE_S", 0.3)
        monkeypatch.setattr(load_guard, "_OMLX_SETTLE_STEP_S", 0.02)
        guard = load_guard.LoadGuard(omlx_url=lambda: "http://omlx")
        it = iter(readings)

        async def _headroom(_client):
            return next(it)

        monkeypatch.setattr(guard, "_headroom", _headroom)
        return guard, load_guard

    @pytest.mark.asyncio
    async def test_growing_headroom_settles(self, monkeypatch):
        gib = 1024**3
        guard, _ = self._guard(monkeypatch, [(17.8 * gib, 0.0), (30.0 * gib, 0.0)])
        assert await guard._omlx_headroom_settles(None, 17.8 * gib, time.monotonic() + 2) is True

    @pytest.mark.asyncio
    async def test_flat_headroom_refuses_after_window(self, monkeypatch):
        gib = 1024**3
        guard, _ = self._guard(monkeypatch, [(17.8 * gib, 0.0)] * 50)
        assert await guard._omlx_headroom_settles(None, 17.8 * gib, time.monotonic() + 2) is False

    @pytest.mark.asyncio
    async def test_advance_waits_after_omlx_free_before_refusing(self, monkeypatch):
        from portal.platform.inference import load_guard

        guard = load_guard.LoadGuard(omlx_url=lambda: "http://omlx")
        calls = {"settle": 0}

        async def _false(*a, **k):
            return False

        async def _settle(*a, **k):
            calls["settle"] += 1
            return True

        monkeypatch.setattr(guard, "_ollama_frees_pending", _false)
        monkeypatch.setattr(guard, "_unfreed_idle_ollama", lambda *a, **k: [])
        monkeypatch.setattr(guard, "_yield_protected_idle", _false)
        monkeypatch.setattr(guard, "_ollama_unfreeable", lambda *a, **k: [])
        monkeypatch.setattr(guard, "_wait_for_landing_releases", _false)
        monkeypatch.setattr(guard, "_wait_for_foreign_omlx_if_covers", _false)
        monkeypatch.setattr(guard, "_omlx_headroom_settles", _settle)

        def _refuse(*a, **k):
            raise load_guard.LoadRefusedError("refused")

        monkeypatch.setattr(guard, "_refuse_blocked_omlx", _refuse)
        await guard._advance_omlx_ollama_capacity(
            None,
            "",
            {},
            17.8,
            None,
            "m",
            20.4,
            17.8,
            time.monotonic() + 5,
            {},
            set(),
            set(),
            omlx_freed=True,
        )
        assert calls["settle"] == 1

    @pytest.mark.asyncio
    async def test_advance_refuses_without_recent_free(self, monkeypatch):
        from portal.platform.inference import load_guard

        guard = load_guard.LoadGuard(omlx_url=lambda: "http://omlx")
        calls = {"settle": 0}

        async def _false(*a, **k):
            return False

        async def _settle(*a, **k):
            calls["settle"] += 1
            return True

        monkeypatch.setattr(guard, "_ollama_frees_pending", _false)
        monkeypatch.setattr(guard, "_unfreed_idle_ollama", lambda *a, **k: [])
        monkeypatch.setattr(guard, "_yield_protected_idle", _false)
        monkeypatch.setattr(guard, "_ollama_unfreeable", lambda *a, **k: [])
        monkeypatch.setattr(guard, "_wait_for_landing_releases", _false)
        monkeypatch.setattr(guard, "_wait_for_foreign_omlx_if_covers", _false)
        monkeypatch.setattr(guard, "_omlx_headroom_settles", _settle)

        def _refuse(*a, **k):
            raise load_guard.LoadRefusedError("refused")

        monkeypatch.setattr(guard, "_refuse_blocked_omlx", _refuse)
        with pytest.raises(load_guard.LoadRefusedError):
            await guard._advance_omlx_ollama_capacity(
                None,
                "",
                {},
                17.8,
                None,
                "m",
                20.4,
                17.8,
                time.monotonic() + 5,
                {},
                set(),
                set(),
                omlx_freed=False,
            )
        assert calls["settle"] == 0
