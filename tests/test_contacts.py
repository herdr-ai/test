"""Tests for contact validation and the name/phone input steps (stage 4)."""

import pytest

from bot.handlers import on_cancel_input, on_name_entered, on_phone_entered
from bot.keyboards import CANCEL_INPUT
from bot.states import BookingStates
from bot.validation import validate_name, validate_phone
from tests.conftest import current_state, make_callback, make_message


class TestValidateName:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("Иван", "Иван"),
            ("  Иван  ", "Иван"),
            ("Иван-Петров", "Иван-Петров"),
            ("Мария Клюевна", "Мария Клюевна"),
            ("O'Brien", "O'Brien"),
            ("John Smith", "John Smith"),
            ("А", None),  # too short
            ("", None),
            ("   ", None),
            ("Иван123", None),  # digits
            ("12345", None),
            ("Иван!!", None),  # punctuation
            ("И" * 65, None),  # too long
        ],
    )
    def test_name(self, raw, expected):
        assert validate_name(raw) == expected

    def test_none_input(self):
        assert validate_name(None) is None


class TestValidatePhone:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("+79991234567", "+79991234567"),
            ("89991234567", "+79991234567"),
            ("8 (999) 123-45-67", "+79991234567"),
            ("+7 (999) 123 45 67", "+79991234567"),
            ("9991234567", "+79991234567"),
            ("  +79991234567  ", "+79991234567"),
            ("12345", None),  # too short
            ("+7999123456", None),  # 10 digits without leading code
            ("abc9991234567", None),  # letters
            ("+799912345678", None),  # too long
            ("", None),
            ("8--9991234567", "+79991234567"),  # odd separators normalized
        ],
    )
    def test_phone(self, raw, expected):
        assert validate_phone(raw) == expected

    def test_none_input(self):
        assert validate_phone(None) is None


class TestNameStep:
    async def _setup(self, bot, state):
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10", time="12:00")

    async def test_valid_name_moves_to_phone(self, bot, state):
        await self._setup(bot, state)
        message = make_message("Иван", bot)

        await on_name_entered(message=message, state=state)

        assert await current_state(state) == BookingStates.entering_phone
        assert (await state.get_data())["name"] == "Иван"

    async def test_invalid_name_reprompted_and_state_kept(self, bot, state):
        await self._setup(bot, state)
        message = make_message("Иван123", bot)

        await on_name_entered(message=message, state=state)

        assert await current_state(state) == BookingStates.entering_name
        assert "некорректно" in bot.last_text().lower()
        assert "name" not in await state.get_data()

    async def test_name_prompt_carries_cancel_button(self, bot, state):
        """Task #40: the name step shows the "Отмена" button."""
        from bot.handlers import on_time_chosen

        await state.set_state(BookingStates.choosing_time)
        await state.update_data(service_id="haircut", date="2026-01-10")
        await on_time_chosen(
            callback=make_callback("time:12:00", bot, make_message("(kb)", bot)),
            state=state,
        )

        sent = bot.edited_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [CANCEL_INPUT]

    async def test_phone_prompt_carries_cancel_button(self, bot, state):
        """Task #40: the phone step shows the "Отмена" button."""
        await self._setup(bot, state)
        message = make_message("Иван", bot)

        await on_name_entered(message=message, state=state)

        sent = bot.sent_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [CANCEL_INPUT]


class TestCancelInputButton:
    """Task #40: the "Отмена" button resets the FSM on the contact steps."""

    async def test_cancel_from_name_step_resets_state(self, bot, state):
        await state.set_state(BookingStates.entering_name)
        await state.update_data(
            service_id="haircut", date="2026-01-10", time="12:00"
        )

        await on_cancel_input(
            callback=make_callback(
                CANCEL_INPUT, bot, make_message("(kb)", bot)
            ),
            state=state,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}

    async def test_cancel_from_name_step_informs_user(self, bot, state):
        await state.set_state(BookingStates.entering_name)
        await state.update_data(service_id="haircut", date="2026-01-10")

        await on_cancel_input(
            callback=make_callback(
                CANCEL_INPUT, bot, make_message("(kb)", bot)
            ),
            state=state,
        )

        assert "отменён" in bot.last_text()

    async def test_cancel_from_phone_step_resets_state(self, bot, state):
        await state.set_state(BookingStates.entering_phone)
        await state.update_data(
            service_id="haircut",
            date="2026-01-10",
            time="12:00",
            name="Иван",
        )

        await on_cancel_input(
            callback=make_callback(
                CANCEL_INPUT, bot, make_message("(kb)", bot)
            ),
            state=state,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}


class TestPhoneStep:
    async def _setup(self, bot, state, repo):
        await state.set_state(BookingStates.entering_phone)
        await state.update_data(
            service_id="haircut",
            date="2026-01-10",
            time="12:00",
            name="Иван",
        )

    async def test_valid_phone_shows_confirmation_card(self, bot, state, repo):
        await self._setup(bot, state, repo)
        message = make_message("8 (999) 123-45-67", bot)

        await on_phone_entered(message=message, state=state, repo=repo)

        # nothing is saved before the client confirms (task #36)
        assert repo.get_bookings() == []
        assert await current_state(state) == BookingStates.confirming
        assert (await state.get_data())["phone"] == "+79991234567"
        text = bot.last_text()
        assert "+79991234567" in text
        assert "Стрижка" in text
        sent = bot.sent_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in sent.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == ["confirm:yes", "confirm:cancel"]

    async def test_confirmation_card_lists_all_details(self, bot, state, repo):
        await self._setup(bot, state, repo)
        message = make_message("+79991234567", bot)

        await on_phone_entered(message=message, state=state, repo=repo)

        text = bot.last_text()
        for expected in ("Стрижка", "1500 ₽", "2026-01-10", "12:00", "Иван", "+79991234567"):
            assert expected in text

    async def test_invalid_phone_reprompted(self, bot, state, repo):
        await self._setup(bot, state, repo)
        message = make_message("12345", bot)

        await on_phone_entered(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.entering_phone
        assert "некорректен" in bot.last_text().lower()
        assert repo.get_bookings() == []
