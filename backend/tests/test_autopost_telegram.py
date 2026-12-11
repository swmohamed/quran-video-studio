"""Telegram Post / Skip: a press is acknowledged, and an old press never stops the run."""
import pytest

from autopost import telegram


@pytest.fixture
def calls(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    log: list = []
    updates = [{"update_id": 7, "callback_query": {
        "id": "cq1", "data": "post:k1", "message": {"message_id": 99, "chat": {"id": 42}}}}]

    def fake(method, timeout=60, **kw):
        log.append((method, kw.get("data", {})))
        if method == "getUpdates":
            return updates if len(log) == 1 else []
        if method == "answerCallbackQuery":
            raise telegram.TelegramError("answerCallbackQuery: query is too old")
        return True

    monkeypatch.setattr(telegram, "_call", fake)
    return log


def test_press_is_read_even_when_too_old_to_answer(calls):
    state: dict = {}
    assert telegram.wait_decision("k1", state, 0) == "post"
    assert state["tgOffset"] == 8
    methods = [m for m, _ in calls]
    assert "answerCallbackQuery" in methods
    edit = [d for m, d in calls if m == "editMessageReplyMarkup"]
    assert edit and edit[0]["message_id"] == 99


def test_press_on_other_video_is_ignored(calls):
    assert telegram.wait_decision("other", {}, 0) is None
