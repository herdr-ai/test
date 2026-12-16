"""Tests for date and time-slot selection steps (stage 3)."""

from unittest.mock import MagicMock

from bot.handlers import on_date_chosen, on_dates_page, on_time_chosen
from bot.repository import BookingRepository, Service
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


async def _to_choosing_date(bot, state, repo):
    """Drive the FSM up to the choosing_date state."""
    message = make_message("/book", bot)
    from bot.handlers import cmd_book

    await cmd_book(message=message, state=state, repo=repo)
    cb_msg = make_message("(kb)", bot)
    from bot.handlers import on_service_chosen

    await on_service_chosen(
        callback=make_callback("service:haircut", bot, cb_msg), state=state, repo=repo
    )


class TestDateChosen:
    async def test_slots_fetched_from_repository(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        spy = MagicMock(wraps=repo)
        cb_msg = make_message("(kb)", bot)

        await on_date_chosen(
            callback=make_callback("date:2026-01-11", bot, cb_msg),
            state=state,
            repo=spy,
        )

        spy.get_slots.assert_called_once_with("2026-01-11")

    async def test_date_saved_and_state_moves_to_time(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_date_chosen(
            callback=make_callback("date:2026-01-11", bot, cb_msg),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_time
        assert await state.get_data() == {
            "service_id": "haircut",
            "date": "2026-01-11",
        }

    async def test_shown_slots_match_repository(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_date_chosen(
            callback=make_callback("date:2026-01-11", bot, cb_msg),
            state=state,
            repo=repo,
        )

        edited = bot.edited_messages()[-1]
        assert "2026-01-11" in edited.text
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        # 2026-01-11 has an extra 18:00 slot in the default repository,
        # plus a trailing "Назад" button (task #37)
        assert callbacks == [
            "time:10:00",
            "time:12:00",
            "time:15:00",
            "time:18:00",
            "back:dates",
        ]

    async def test_date_without_slots_shows_alert(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        empty_repo = BookingRepository()
        empty_repo.add_service(Service("haircut", "Стрижка", 1500))
        empty_repo.add_slot("2026-02-01", "10:00")  # has dates but this one is empty
        await _to_choosing_date(bot, state, empty_repo)
        cb_msg = make_message("(kb)", bot)

        await on_date_chosen(
            callback=make_callback("date:2026-03-01", bot, cb_msg),
            state=state,
            repo=empty_repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True


class TestDatesPage:
    async def test_pagination_switches_page(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_dates_page(
            callback=make_callback("dates_page:1", bot, cb_msg), repo=repo
        )

        edited = bot.edited_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        assert "date:2026-01-10" not in callbacks
        assert "dates_page:0" in callbacks

    async def test_pagination_keeps_fsm_state(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_dates_page(
            callback=make_callback("dates_page:1", bot, cb_msg), repo=repo
        )

        assert await current_state(state) == BookingStates.choosing_date


class TestTimeChosen:
    async def _to_choosing_time(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)
        await on_date_chosen(
            callback=make_callback("date:2026-01-10", bot, cb_msg),
            state=state,
            repo=repo,
        )

    async def test_time_saved_into_context(self, bot, state, repo):
        await self._to_choosing_time(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_time_chosen(
            callback=make_callback("time:12:00", bot, cb_msg), state=state
        )

        assert await state.get_data() == {
            "service_id": "haircut",
            "date": "2026-01-10",
            "time": "12:00",
        }

    async def test_state_moves_to_entering_name(self, bot, state, repo):
        await self._to_choosing_time(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_time_chosen(
            callback=make_callback("time:12:00", bot, cb_msg), state=state
        )

        assert await current_state(state) == BookingStates.entering_name
        assert "имя" in bot.edited_messages()[-1].text.lower()
