"""Tests for /start, /book, /help, the fallback handler, the main menu
button and the service callback."""

from bot.handlers import (
    HELP_TEXT,
    cmd_book,
    cmd_help,
    cmd_start,
    on_fallback_message,
    on_service_chosen,
    on_start_book,
)
from bot.keyboards import START_BOOK
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


class TestStartCommand:
    async def test_start_clears_fsm_and_replies(self, bot, state):
        await state.set_state(BookingStates.choosing_service)
        message = make_message("/start", bot)

        await cmd_start(message=message, state=state)

        assert await current_state(state) is None
        assert "барбершоп" in bot.last_text()
        assert len(bot.sent_messages()) == 1

    async def test_start_sends_main_menu_keyboard(self, bot, state):
        # Task #41: the greeting comes with the "Записаться" button instead
        # of the textual "отправьте /book" instruction.
        message = make_message("/start", bot)

        await cmd_start(message=message, state=state)

        sent = bot.sent_messages()[-1]
        assert sent.reply_markup is not None
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [START_BOOK]
        texts = [
            btn.text for row in sent.reply_markup.inline_keyboard for btn in row
        ]
        assert any("Записаться" in t for t in texts)
        assert "/book" not in sent.text

    async def test_start_without_previous_state(self, bot, state):
        message = make_message("/start", bot)

        await cmd_start(message=message, state=state)

        assert await current_state(state) is None


class TestBookCommand:
    async def test_book_sets_choosing_service_state(self, bot, state, repo):
        message = make_message("/book", bot)

        await cmd_book(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_service

    async def test_book_sends_services_list_with_prices(self, bot, state, repo):
        message = make_message("/book", bot)

        await cmd_book(message=message, state=state, repo=repo)

        sent = bot.sent_messages()[-1]
        assert sent.reply_markup is not None
        texts = [
            btn.text for row in sent.reply_markup.inline_keyboard for btn in row
        ]
        assert "Стрижка — 1500 ₽" in texts
        assert "Бритьё бороды — 800 ₽" in texts
        assert "Окрашивание — 3500 ₽" in texts

    async def test_book_callback_data_uses_service_ids(self, bot, state, repo):
        message = make_message("/book", bot)

        await cmd_book(message=message, state=state, repo=repo)

        sent = bot.sent_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == ["service:haircut", "service:beard", "service:coloring"]


class TestHelpCommand:
    """Task #43: /help lists the available commands."""

    async def test_help_lists_all_commands(self, bot, state):
        message = make_message("/help", bot)

        await cmd_help(message=message)

        text = bot.last_text()
        for command in ("/start", "/book", "/my_bookings", "/back", "/help"):
            assert command in text

    async def test_help_mentions_my_bookings(self, bot, state):
        message = make_message("/help", bot)

        await cmd_help(message=message)

        assert "/my_bookings" in bot.last_text()

    async def test_help_sends_exactly_one_message(self, bot, state):
        message = make_message("/help", bot)

        await cmd_help(message=message)

        assert len(bot.sent_messages()) == 1
        assert bot.last_text() == HELP_TEXT

    async def test_help_does_not_touch_fsm_state(self, bot, state):
        # An unfinished booking must survive the help request.
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10")
        message = make_message("/help", bot)

        await cmd_help(message=message)

        assert await current_state(state) == BookingStates.entering_name
        assert await state.get_data() == {"service_id": "haircut", "date": "2026-01-10"}

    async def test_help_works_without_previous_state(self, bot, state):
        message = make_message("/help", bot)

        await cmd_help(message=message)

        assert await current_state(state) is None
        assert "/book" in bot.last_text()


class TestFallbackHandler:
    """Task #43: arbitrary text outside an active FSM state gets a hint."""

    async def test_fallback_replies_with_hint(self, bot, state):
        message = make_message("привет", bot)

        await on_fallback_message(message=message)

        text = bot.last_text()
        assert "/help" in text
        assert len(bot.sent_messages()) == 1

    async def test_fallback_mentions_book_command(self, bot, state):
        message = make_message("как дела?", bot)

        await on_fallback_message(message=message)

        assert "/book" in bot.last_text()

    async def test_fallback_does_not_change_fsm_state(self, bot, state):
        message = make_message("случайный текст", bot)

        await on_fallback_message(message=message)

        assert await current_state(state) is None
        assert await state.get_data() == {}

    async def test_fallback_for_unknown_command_points_to_help(self, bot, state):
        message = make_message("/foobar", bot)

        await on_fallback_message(message=message)

        assert "/help" in bot.last_text()


class TestStartBookButton:
    """Task #41: the "Записаться" main menu button starts the booking flow."""

    async def _press(self, bot, state, repo):
        message = make_message("/start", bot)
        await cmd_start(message=message, state=state)
        callback = make_callback(START_BOOK, bot, make_message("(menu)", bot))
        await on_start_book(callback=callback, state=state, repo=repo)
        return callback

    async def test_button_sets_choosing_service_state(self, bot, state, repo):
        await self._press(bot, state, repo)
        assert await current_state(state) == BookingStates.choosing_service

    async def test_button_shows_services_keyboard(self, bot, state, repo):
        await self._press(bot, state, repo)
        edited = bot.edited_messages()[-1]
        assert edited.reply_markup is not None
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == ["service:haircut", "service:beard", "service:coloring"]

    async def test_button_answered(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        callback = await self._press(bot, state, repo)
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers
        assert callback.id == "q1"

    async def test_button_resets_previous_dialog(self, bot, state, repo):
        # Pressing the button from an unfinished dialog restarts it cleanly.
        message = make_message("/book", bot)
        await cmd_book(message=message, state=state, repo=repo)
        await state.update_data(service_id="beard", date="2026-01-10")

        await self._press(bot, state, repo)

        assert await state.get_data() == {}
        assert await current_state(state) == BookingStates.choosing_service


class TestServiceChosen:
    async def _choose(self, bot, state, repo, data="service:haircut"):
        message = make_message("/book", bot)
        await cmd_book(message=message, state=state, repo=repo)
        callback_msg = make_message("(keyboard)", bot)
        callback = make_callback(data, bot, callback_msg)
        await on_service_chosen(callback=callback, state=state, repo=repo)
        return callback

    async def test_service_saved_into_fsm_context(self, bot, state, repo):
        await self._choose(bot, state, repo)
        assert await state.get_data() == {"service_id": "haircut"}

    async def test_state_moves_to_choosing_date(self, bot, state, repo):
        await self._choose(bot, state, repo)
        assert await current_state(state) == BookingStates.choosing_date

    async def test_edited_message_shows_service_and_asks_date(self, bot, state, repo):
        await self._choose(bot, state, repo)
        edited = bot.edited_messages()[-1]
        assert "Стрижка — 1500 ₽" in edited.text
        assert "Выберите дату" in edited.text
        assert edited.reply_markup is not None

    async def test_callback_answered(self, bot, state, repo):
        callback = await self._choose(bot, state, repo)
        # FakeBot records AnswerCallbackQuery as an outgoing method
        from aiogram.methods import AnswerCallbackQuery

        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers  # callback.answer() was called
        assert callback.id == "q1"

    async def test_unknown_service_shows_alert_and_keeps_state(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        await self._choose(bot, state, repo, data="service:massage")

        assert await current_state(state) == BookingStates.choosing_service
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True
        assert "нет" in answers[-1].text

    async def test_each_service_id_saved(self, bot, state, repo):
        for service_id in ("beard", "coloring"):
            message = make_message("/book", bot)
            await cmd_book(message=message, state=state, repo=repo)
            callback_msg = make_message("(keyboard)", bot)
            callback = make_callback(f"service:{service_id}", bot, callback_msg)
            await on_service_chosen(callback=callback, state=state, repo=repo)
            assert await state.get_data() == {"service_id": service_id}
