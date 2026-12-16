"""Tests for /start, /book and the service-selection callback (stage 2)."""

from bot.handlers import cmd_book, cmd_start, on_service_chosen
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
