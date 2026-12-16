"""Unit tests for the confirmation card, confirm/cancel handlers (task #36).

Covers: repository calls on confirmation, message delivery to the user and
the admin chat (ADMIN_CHAT_ID), and FSM state reset on cancel.
"""

from unittest.mock import MagicMock

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage

from bot.handlers import (
    on_start_book,
    on_cancel_chosen,
    on_confirm_chosen,
    on_date_chosen,
    on_name_entered,
    on_phone_entered,
    on_service_chosen,
    on_time_chosen,
)
from bot.keyboards import START_BOOK, confirm_keyboard
from bot.repository import Booking
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


async def _to_confirming(bot, state, repo):
    """Drive the FSM from the "Записаться" button up to the confirmation card."""
    await on_start_book(
        callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
        state=state,
        repo=repo,
    )
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_date_chosen(
        callback=make_callback("date:2026-01-10", bot, make_message("(kb)", bot)),
        state=state,
        repo=repo,
    )
    await on_time_chosen(
        callback=make_callback("time:10:00", bot, make_message("(kb)", bot)),
        state=state,
    )
    await on_name_entered(message=make_message("Иван", bot), state=state)
    await on_phone_entered(
        message=make_message("+79991234567", bot), state=state, repo=repo
    )


class TestConfirmKeyboard:
    def test_confirm_and_cancel_buttons(self):
        kb = confirm_keyboard()
        texts = [btn.text for row in kb.inline_keyboard for btn in row]
        callbacks = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert texts == ["Подтвердить", "Отменить"]
        assert callbacks == ["confirm:yes", "confirm:cancel"]


class TestConfirmationCard:
    async def test_card_shown_after_valid_phone(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        assert await current_state(state) == BookingStates.confirming
        assert repo.get_bookings() == []
        card = bot.sent_messages()[-1]
        assert "Проверьте данные записи" in card.text
        for expected in ("Стрижка", "1500 ₽", "2026-01-10", "10:00", "Иван", "+79991234567"):
            assert expected in card.text
        callbacks = [
            btn.callback_data
            for row in card.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == ["confirm:yes", "confirm:cancel"]


class TestConfirmChosen:
    async def test_booking_saved_with_confirmed_status(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        spy = MagicMock(wraps=repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=spy,
            bot=bot,
        )

        spy.save_booking.assert_called_once()
        saved = spy.save_booking.call_args.args[0]
        assert saved == Booking(
            service_id="haircut",
            service_title="Стрижка",
            price=1500,
            date="2026-01-10",
            time="10:00",
            name="Иван",
            phone="+79991234567",
            status="confirmed",
        )
        assert saved.status == "confirmed"
        assert repo.get_bookings() == [saved]

    async def test_state_reset_and_user_notified(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}
        edited = bot.edited_messages()[-1]
        assert isinstance(edited, EditMessageText)
        assert "подтверждена" in edited.text
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].text == "Запись подтверждена"

    async def test_admin_notified_when_chat_id_configured(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "777")
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        admin_msgs = [m for m in bot.sent_messages() if m.chat_id == 777]
        assert len(admin_msgs) == 1
        text = admin_msgs[0].text
        for expected in ("Новая запись", "Стрижка", "1500 ₽", "2026-01-10", "10:00", "Иван", "+79991234567"):
            assert expected in text

    async def test_no_admin_message_without_chat_id(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert [m for m in bot.sent_messages() if m.chat_id != 100] == []

    async def test_empty_admin_chat_id_ignored(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "   ")
        await _to_confirming(bot, state, repo)

        await on_confirm_chosen(
            callback=make_callback("confirm:yes", bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
            bot=bot,
        )

        assert [m for m in bot.sent_messages() if m.chat_id != 100] == []


class TestCancelChosen:
    async def test_state_reset_and_user_notified(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}
        edited = bot.edited_messages()[-1]
        assert isinstance(edited, EditMessageText)
        assert "отменена" in edited.text
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].text == "Отменено"

    async def test_nothing_saved_on_cancel(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert repo.get_bookings() == []

    async def test_no_admin_message_on_cancel(self, bot, state, repo, monkeypatch):
        monkeypatch.setenv("ADMIN_CHAT_ID", "777")
        await _to_confirming(bot, state, repo)

        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        assert [m for m in bot.sent_messages() if m.chat_id == 777] == []

    async def test_new_booking_possible_after_cancel(self, bot, state, repo):
        await _to_confirming(bot, state, repo)
        await on_cancel_chosen(
            callback=make_callback("confirm:cancel", bot, make_message("(kb)", bot)),
            state=state,
        )

        # the "Записаться" button starts a fresh booking from any state
        await on_start_book(
            callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_service
