"""Portal 5 v7.0.0 — Telegram Channel Adapter

Receives Telegram updates, forwards to Portal Pipeline, streams response back.
Thin adapter: no routing logic — all intelligence is in portal_pipeline/.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import suppress

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from portal_channels.dispatcher import VALID_WORKSPACES, is_valid_workspace
from portal_channels.telegram import jarvis_control
from portal_channels.telegram.arm_bridge import (
    ArmTelegramStore,
    default_arm_telegram_path,
    send_outbox_once,
)

logger = logging.getLogger(__name__)

DEFAULT_WORKSPACE = os.environ.get("TELEGRAM_DEFAULT_WORKSPACE", "auto")


def _get_token() -> str:
    """Read bot token from environment. Raises clear error if missing."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise RuntimeError(
            "TELEGRAM_BOT_TOKEN is not set. Get a token from @BotFather and add it to .env"
        )
    return token


def _allowed_users() -> set[int]:
    raw = os.environ.get("TELEGRAM_USER_IDS", "")
    return {int(uid.strip()) for uid in raw.split(",") if uid.strip().isdigit()}


def _is_allowed(user_id: int) -> bool:
    allowed = _allowed_users()
    return not allowed or user_id in allowed


async def handle_arm_gate_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    data = query.data if query else None
    if not query or not user or not isinstance(data, str):
        return
    parts = data.split(":")
    if len(parts) != 3 or parts[0] != "arm" or parts[2] not in {"approve", "deny"}:
        await query.answer("Invalid orchestration gate.", show_alert=True)
        return
    store = ArmTelegramStore(default_arm_telegram_path())
    accepted = store.decide(parts[1], parts[2], user.id, _allowed_users())
    if not accepted:
        await query.answer(
            "This request is closed or you are not an authorized operator.", show_alert=True
        )
        return
    await query.answer(f"Orchestration bite {parts[2]}d.")
    if query.message:
        await query.edit_message_text(
            f"{query.message.text}\n\nDecision: {parts[2]}d by {user.id}."
        )


async def _arm_outbox(application: Application) -> None:
    if not _orchestration_enabled():
        return
    store = ArmTelegramStore(default_arm_telegram_path())
    while True:
        if not _orchestration_enabled():
            return
        try:
            await send_outbox_once(
                store,
                application.bot,
                _allowed_users(),
                _arm_keyboard,
                control_keyboard=lambda task_id: jarvis_control.notice_keyboard(store, task_id),
            )
        except Exception as exc:
            logger.error("Orchestration Telegram outbox failed: %s", exc)
        await asyncio.sleep(2)


async def _arm_post_init(application: Application) -> None:
    if _orchestration_enabled():
        application.bot_data["arm_outbox_task"] = asyncio.create_task(_arm_outbox(application))


async def _arm_post_shutdown(application: Application) -> None:
    task = application.bot_data.get("arm_outbox_task")
    if isinstance(task, asyncio.Task):
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def _arm_keyboard(request_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Approve", callback_data=f"arm:{request_id}:approve"),
                InlineKeyboardButton("Deny", callback_data=f"arm:{request_id}:deny"),
            ]
        ]
    )


def _orchestration_enabled() -> bool:
    from portal.platform.wiki.adapters.modules import enabled_modules

    return "orchestration" in enabled_modules()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_message:
        return
    await update.effective_message.reply_text(
        "🤖 Portal 5 v7.0.0 — Local AI Assistant\n\n"
        "Send any message to chat.\n"
        "Commands:\n"
        "/workspace [name] — switch workspace\n"
        "  Available: auto, auto-daily, auto-coding, auto-security, auto-spl,\n"
        "             auto-reasoning, auto-research, auto-documents, auto-vision,\n"
        "             auto-audio, auto-compliance, auto-general-uncensored\n"
        "  Variants: auto-audio::image, auto-audio::music, auto-audio::video,\n"
        "            auto-coding::cad, auto-research::data,\n"
        "            auto-general-uncensored::creative, auto-general-uncensored::throwaway,\n"
        "            auto-documents::extract-uncensored\n"
        "  (see /workspaces for the full canonical list)\n"
        "/clear — clear conversation history\n"
        "/workspaces — list all available workspaces"
    )


async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_message:
        return
    if context.user_data is not None:
        context.user_data.clear()
    await update.effective_message.reply_text("Conversation history cleared.")


async def list_workspaces(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_message:
        return
    text = "Available workspaces:\n" + "\n".join(f"  • {ws}" for ws in sorted(VALID_WORKSPACES))
    await update.effective_message.reply_text(text)


async def set_workspace(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_message:
        return
    if context.user_data is None:
        return
    args = context.args
    if args:
        ws = args[0].lower().strip()
        if not is_valid_workspace(ws):
            await update.effective_message.reply_text(
                f"Unknown workspace: {ws!r}\nUse /workspaces to see available options."
            )
            return
        context.user_data["workspace"] = ws
        await update.effective_message.reply_text(f"Workspace set to: {ws}")
    else:
        current = context.user_data.get("workspace", DEFAULT_WORKSPACE)
        await update.effective_message.reply_text(
            f"Current workspace: {current}\nUsage: /workspace <name>"
        )


async def _routed_to_jarvis(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    """Any '/jarvis ...' or plain 'jarvis <verb>' goes to Jarvis, never the chat model."""
    from portal_channels.telegram import jarvis_control

    if jarvis_control.is_jarvis_slash(text):
        await jarvis_control.handle_jarvis(update, context)
        return True
    if not _orchestration_enabled():
        return False
    if not jarvis_control.is_plain_jarvis(text):
        return False
    await jarvis_control.handle_jarvis(update, context)
    return True


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.effective_message or not update.effective_user:
        return
    if not _is_allowed(update.effective_user.id):
        await update.effective_message.reply_text("Unauthorized.")
        return

    user_text = update.effective_message.text or ""
    if not user_text.strip() or await _routed_to_jarvis(update, context, user_text):
        return

    try:
        # user_data is always a dict in PTB; None guard is incorrect (assignment doesn't persist)
        # Use safe .get() throughout instead
        workspace = (context.user_data or {}).get("workspace", DEFAULT_WORKSPACE)
        logger.info(
            "Telegram chat message user=%s workspace=%s", update.effective_user.id, workspace
        )

        # Bounded conversation history with time-based eviction (P11).
        # - Sliding window: last 20 messages
        # - Eviction: messages older than 24h, even if under the 20-msg window
        #   (prevents unbounded memory growth for always-on bot with sparse users)
        history_max_msgs = 20
        history_max_age_sec = 24 * 3600

        now = time.time()
        raw_history: list[dict] = list((context.user_data or {}).get("history", []))
        raw_timestamps: list[float] = list((context.user_data or {}).get("history_timestamps", []))

        raw_history.append({"role": "user", "content": user_text})
        raw_timestamps.append(now)

        # Apply both constraints: newest 20 messages, then drop any older than 24h.
        # If timestamps list is shorter (old session without timestamps), fall back to
        # count-based eviction only — prevents ValueError from strict zip mismatch.
        cutoff = now - history_max_age_sec
        if len(raw_timestamps) >= len(raw_history):
            # Timestamps are complete — use time + count eviction
            zipped = list(zip(raw_history, raw_timestamps, strict=True))
            zipped.sort(key=lambda x: x[1], reverse=True)
            zipped = zipped[:history_max_msgs]
            zipped = [(msg, ts) for msg, ts in zipped if ts > cutoff]
            zipped.sort(key=lambda x: x[1])
            raw_history, raw_timestamps = zip(*zipped, strict=True) if zipped else ([], [])
            raw_history, raw_timestamps = list(raw_history), list(raw_timestamps)
        else:
            # Timestamps incomplete (e.g. old session) — count-based only
            raw_history = raw_history[-history_max_msgs:]

        await update.effective_message.chat.send_action("typing")

        try:
            from portal_channels.dispatcher import call_pipeline_async

            reply = await call_pipeline_async(user_text, workspace, history=raw_history[:-1])
        except Exception as e:
            logger.error("Pipeline error: %s", e)
            reply = f"⚠️ Pipeline error: {e}"

        raw_history.append({"role": "assistant", "content": reply})
        raw_timestamps.append(now)
        if context.user_data is not None:
            context.user_data["history"] = raw_history
            context.user_data["history_timestamps"] = raw_timestamps

        # Telegram 4096-char message limit
        # Try Markdown first; fall back to plain text on parse errors (e.g. unmatched *, _, `)
        chunks = [reply[i : i + 4000] for i in range(0, len(reply), 4000)]
        try:
            for chunk in chunks:
                await update.effective_message.reply_text(chunk, parse_mode="Markdown")
        except Exception as e:
            logger.warning("Markdown send failed, falling back to plain text: %s", e)
            for chunk in chunks:
                await update.effective_message.reply_text(chunk)
    except Exception as e:
        logger.error("Unexpected error in handle_message: %s", e, exc_info=True)
        try:
            await update.effective_message.reply_text(
                f"⚠️ Unexpected error: {e}\n\nCheck bot logs for details."
            )
        except Exception:
            logger.error("Failed to send error message to user", exc_info=True)


def build_app() -> Application:
    """Build the Telegram Application. Reads TELEGRAM_BOT_TOKEN here, not at import."""
    token = _get_token()
    arm_enabled = _orchestration_enabled()
    builder = Application.builder().token(token)
    if arm_enabled:
        builder = builder.post_init(_arm_post_init).post_shutdown(_arm_post_shutdown)
    app = builder.build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("clear", clear))
    app.add_handler(CommandHandler("workspace", set_workspace))
    app.add_handler(CommandHandler("workspaces", list_workspaces))
    app.add_handler(CommandHandler("jarvis", jarvis_control.handle_jarvis))
    app.add_handler(
        MessageHandler(
            filters.TEXT & filters.Regex(r"(?i)^\s*/jarvis(?:@\S+)?(?:[,:]|\s|$)"),
            jarvis_control.handle_jarvis,
        )
    )
    if arm_enabled:
        app.add_handler(CallbackQueryHandler(handle_arm_gate_callback, pattern=r"^arm:"))
        app.add_handler(CallbackQueryHandler(jarvis_control.handle_callback, pattern=r"^jv:"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app


if __name__ == "__main__":
    from portal.platform.mcp_host.logging_config import configure_service_logging

    configure_service_logging()
    # httpx logs every request URL at INFO, and Telegram puts the bot token in the URL path.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    build_app().run_polling()
