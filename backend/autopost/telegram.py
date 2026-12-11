"""Approval over Telegram: send the preview with Post / Skip buttons, read the answer.

Env: TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_CHAT_ID (your own chat id).
Only button presses from that chat are accepted.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests


class TelegramError(RuntimeError):
    pass


def _cfg() -> tuple[str, str]:
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not tok or not chat:
        raise TelegramError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID for approval mode.")
    return tok, chat


def _call(method: str, timeout: int = 60, **kw) -> dict:
    tok, _ = _cfg()
    r = requests.post(f"https://api.telegram.org/bot{tok}/{method}", timeout=timeout, **kw)
    body = r.json()
    if not body.get("ok"):
        raise TelegramError(f"{method}: {body.get('description')}")
    return body["result"]


def send_for_approval(video: Path, text: str, key: str) -> int:
    """Sends the video (Telegram bots accept up to 50 MB) with Post / Skip buttons."""
    _, chat = _cfg()
    markup = {"inline_keyboard": [[{"text": "✅ Post", "callback_data": f"post:{key}"},
                                   {"text": "⏭ Skip", "callback_data": f"skip:{key}"}]]}
    with open(video, "rb") as fh:
        msg = _call("sendVideo", timeout=300, files={"video": fh},
                    data={"chat_id": chat, "caption": text[:1024], "supports_streaming": "true",
                          "reply_markup": json.dumps(markup)})
    return msg["message_id"]


def notify(text: str) -> None:
    _, chat = _cfg()
    _call("sendMessage", data={"chat_id": chat, "text": text[:4096]})


TOAST = {"post": "✅ تمام، هنشره على TikTok دلوقتي", "skip": "⏭ تم التخطي"}


def _quiet(method: str, **data) -> None:
    """Best-effort call. Telegram refuses to answer a press after a while
    ("query is too old"); that must never stop the run, or the press is read
    again and fails again on every run."""
    try:
        _call(method, data=data)
    except Exception:
        pass


def wait_decision(key: str, state: dict, timeout_s: int) -> str | None:
    """Polls for 'post' or 'skip' on this key (timeout_s=0: one quick check). None = no answer yet.
    state['tgOffset'] is kept so old presses are not read twice.
    A press is answered at once (a toast) and its buttons are removed, so you can see it landed."""
    _, chat = _cfg()
    end = time.time() + timeout_s
    while True:
        wait = int(max(0, min(50, end - time.time())))
        updates = _call("getUpdates", timeout=wait + 20, data={
            "offset": state.get("tgOffset", 0), "timeout": wait, "allowed_updates": '["callback_query"]'})
        for u in updates:
            state["tgOffset"] = u["update_id"] + 1
            cq = u.get("callback_query") or {}
            msg = cq.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != str(chat):
                continue
            action, _, k = (cq.get("data") or "").partition(":")
            if k == key and action in ("post", "skip"):
                _quiet("answerCallbackQuery", callback_query_id=cq.get("id", ""), text=TOAST[action])
                if msg.get("message_id"):
                    _quiet("editMessageReplyMarkup", chat_id=chat, message_id=msg["message_id"],
                           reply_markup=json.dumps({"inline_keyboard": []}))
                return action
            # A press on an older video that is already done or dropped.
            _quiet("answerCallbackQuery", callback_query_id=cq.get("id", ""),
                   text="الفيديو ده خلص أو اتشال")
        if time.time() >= end and not updates:
            return None
