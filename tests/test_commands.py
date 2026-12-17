"""Tests for /start, /book, /help, the fallback handler, the main menu
buttons (inline and Reply, task #46) and the service callback."""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from bot.handlers import (
    HELP_TEXT,
    cmd_book,
    cmd_help,
    cmd_start,
    on_fallback_message,
    on_reply_book,
    on_reply_bookings,
    on_reply_help,
    on_service_chosen,
    on_start_book,
)
from bot.keyboards import (
    REPLY_BOOKINGS_TEXT,
    REPLY_BOOK_TEXT,
    REPLY_HELP_TEXT,
    START_BOOK,
)
from bot.repository import Booking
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

    async def test_start_sends_main_menu_reply_keyboard(self, bot, state):
        # Task #46: the greeting comes with the Reply keyboard of the main
        # command buttons instead of the inline menu of task #41.
        message = make_message("/start", bot)

        await cmd_start(message=message, state=state)

        sent = bot.sent_messages()[-1]
        kb = sent.reply_markup
        assert isinstance(kb, ReplyKeyboardMarkup)
        assert kb.resize_keyboard is True
        texts = [btn.text for row in kb.keyboard for btn in row]
        assert texts == [REPLY_BOOK_TEXT, REPLY_BOOKINGS_TEXT, REPLY_HELP_TEXT]
        assert all(
            isinstance(btn, KeyboardButton)
            for row in kb.keyboard
            for btn in row
        )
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

    async def test_help_lists_all_commands(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        text = bot.last_text()
        for command in ("/start", "/book", "/my_bookings", "/back", "/help"):
            assert command in text

    async def test_help_mentions_my_bookings(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert "/my_bookings" in bot.last_text()

    async def test_help_sends_exactly_one_message(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert len(bot.sent_messages()) == 1
        # Task #47: the answer starts with the commands list and carries
        # the active bookings count (0 on a repository without bookings).
        text = bot.last_text()
        assert text.startswith(HELP_TEXT)
        assert "Активных броней: 0" in text

    async def test_help_does_not_touch_fsm_state(self, bot, state, repo):
        # An unfinished booking must survive the help request.
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10")
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

        assert await current_state(state) == BookingStates.entering_name
        assert await state.get_data() == {"service_id": "haircut", "date": "2026-01-10"}

    async def test_help_works_without_previous_state(self, bot, state, repo):
        message = make_message("/help", bot)

        await cmd_help(message=message, repo=repo)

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


class TestReplyKeyboardButtons:
    """Task #46: the Reply-keyboard button texts drive the main commands."""

    async def test_book_button_starts_booking_flow(self, bot, state, repo):
        message = make_message(REPLY_BOOK_TEXT, bot)

        await on_reply_book(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_service
        sent = bot.sent_messages()[-1]
        assert sent.reply_markup is not None
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == ["service:haircut", "service:beard", "service:coloring"]

    async def test_book_button_resets_previous_dialog(self, bot, state, repo):
        # Pressing the button from an unfinished dialog restarts it cleanly.
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="beard", date="2026-01-10")
        message = make_message(REPLY_BOOK_TEXT, bot)

        await on_reply_book(message=message, state=state, repo=repo)

        assert await state.get_data() == {}
        assert await current_state(state) == BookingStates.choosing_service

    def _save_confirmed_booking(self, repo) -> None:
        repo.save_booking(
            Booking(
                service_id="haircut",
                service_title="Стрижка",
                price=1500,
                date="2026-01-10",
                time="10:00",
                name="Иван",
                phone="+79991234567",
                user_id=42,
                status="confirmed",
            )
        )

    async def test_bookings_button_lists_user_bookings(self, bot, state, repo):
        self._save_confirmed_booking(repo)
        message = make_message(REPLY_BOOKINGS_TEXT, bot)

        await on_reply_bookings(message=message, repo=repo)

        text = bot.last_text()
        assert "Стрижка" in text
        assert "2026-01-10" in text
        assert "10:00" in text

    async def test_bookings_button_without_bookings(self, bot, state, repo):
        message = make_message(REPLY_BOOKINGS_TEXT, bot)

        await on_reply_bookings(message=message, repo=repo)

        assert "нет активных записей" in bot.last_text()

    async def test_bookings_button_does_not_touch_fsm(self, bot, state, repo):
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="beard")
        message = make_message(REPLY_BOOKINGS_TEXT, bot)

        await on_reply_bookings(message=message, repo=repo)

        assert await current_state(state) == BookingStates.entering_name
        assert await state.get_data() == {"service_id": "beard"}

    async def test_help_button_sends_help_text(self, bot, state, repo):
        message = make_message(REPLY_HELP_TEXT, bot)

        await on_reply_help(message=message, repo=repo)

        assert bot.last_text().startswith(HELP_TEXT)
        assert "Активных броней: 0" in bot.last_text()
        assert len(bot.sent_messages()) == 1

    async def test_help_button_does_not_touch_fsm(self, bot, state, repo):
        # An unfinished booking must survive pressing the help button.
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10")
        message = make_message(REPLY_HELP_TEXT, bot)

        await on_reply_help(message=message, repo=repo)

        assert await current_state(state) == BookingStates.entering_name
        assert await state.get_data() == {"service_id": "haircut", "date": "2026-01-10"}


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

    async def test_state_moves_to_choosing_master(self, bot, state, repo):
        # task #57: the service choice is followed by the master selection
        await self._choose(bot, state, repo)
        assert await current_state(state) == BookingStates.choosing_master

    async def test_edited_message_shows_service_and_asks_master(self, bot, state, repo):
        await self._choose(bot, state, repo)
        edited = bot.edited_messages()[-1]
        assert "Стрижка — 1500 ₽" in edited.text
        assert "Выберите мастера" in edited.text
        assert edited.reply_markup is not None

    async def test_service_without_masters_shows_alert(self, bot, state):
        # task #57: a service no master provides cannot be booked
        from aiogram.methods import AnswerCallbackQuery

        from bot.repository import BookingRepository, Service

        empty_repo = BookingRepository()
        empty_repo.add_service(Service("massage", "Массаж", 2000))
        await cmd_book(
            message=make_message("/book", bot), state=state, repo=empty_repo
        )
        await on_service_chosen(
            callback=make_callback(
                "service:massage", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=empty_repo,
        )

        assert await current_state(state) == BookingStates.choosing_service
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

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
