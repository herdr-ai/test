"""Shared fixtures and Telegram API mocks for the booking bot tests."""

from datetime import datetime, timezone
from typing import List

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import EditMessageText, SendMessage
from aiogram.types import CallbackQuery, Chat, Contact, Message, User

from bot.repository import build_default_repository


class FakeBot:
    """Minimal stand-in for aiogram.Bot recording every outgoing method."""

    def __init__(self) -> None:
        self.sent: List = []

    async def __call__(self, method):
        self.sent.append(method)
        return None

    # -- inspection helpers ---------------------------------------------------
    def sent_messages(self) -> List[SendMessage]:
        return [m for m in self.sent if isinstance(m, SendMessage)]

    def edited_messages(self) -> List[EditMessageText]:
        return [m for m in self.sent if isinstance(m, EditMessageText)]

    def last_text(self) -> str:
        """Text of the last message sent or edited."""
        candidates = self.sent_messages() + self.edited_messages()
        return candidates[-1].text if candidates else ""


def make_user(user_id: int = 42) -> User:
    return User(id=user_id, is_bot=False, first_name="Tester")


def make_message(
    text: str, bot: FakeBot, chat_id: int = 100, user_id: int = 42
) -> Message:
    """A real aiogram Message bound to the FakeBot (Telegram API mocked)."""
    message = Message(
        message_id=len(bot.sent) + 1,
        date=datetime.now(timezone.utc),
        chat=Chat(id=chat_id, type="private"),
        from_user=make_user(user_id),
        text=text,
    )
    return message.as_(bot)


def make_contact_message(
    phone_number: str,
    bot: FakeBot,
    chat_id: int = 100,
    user_id: int = 42,
    first_name: str = "Tester",
) -> Message:
    """A Message carrying a shared contact (task #55), bound to the FakeBot.

    Stands in for a message produced by the "Поделиться контактом" button:
    ``message.contact`` is set and ``message.text`` stays None.
    """
    message = Message(
        message_id=len(bot.sent) + 1,
        date=datetime.now(timezone.utc),
        chat=Chat(id=chat_id, type="private"),
        from_user=make_user(user_id),
        contact=Contact(phone_number=phone_number, first_name=first_name),
    )
    return message.as_(bot)


def make_callback(
    data: str, bot: FakeBot, message: Message, query_id: str = "q1"
) -> CallbackQuery:
    """A real aiogram CallbackQuery bound to the FakeBot."""
    callback = CallbackQuery(
        id=query_id,
        from_user=make_user(),
        chat_instance=str(message.chat.id),
        message=message,
        data=data,
    )
    return callback.as_(bot)


@pytest.fixture(autouse=True)
def _clean_admin_chat(monkeypatch):
    """ADMIN_CHAT_ID must not leak from the host environment into tests."""
    monkeypatch.delenv("ADMIN_CHAT_ID", raising=False)


@pytest.fixture(autouse=True)
def _fixed_calendar_today(monkeypatch):
    """Pin the inline calendar's "today" to a fixed date (task #58).

    The demo repository schedules the masters in January 2026 and the
    calendar only offers dates that are not in the past, so "today" is
    frozen just before the first demo date: the suite then behaves the
    same no matter which day it is run on.
    """
    from datetime import date as _date

    import bot.handlers as handlers_module

    monkeypatch.setattr(handlers_module, "_today", lambda: _date(2026, 1, 9))


@pytest.fixture
def bot() -> FakeBot:
    return FakeBot()


@pytest.fixture
def repo():
    return build_default_repository()


@pytest.fixture
def state() -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=100, user_id=42)
    )


async def current_state(state: FSMContext) -> State | None:
    return await state.get_state()
