"""Tests for contact validation and the name/phone input steps (stage 4)."""

import pytest
from aiogram.types import ReplyKeyboardMarkup, ReplyKeyboardRemove

from bot.handlers import (
    on_cancel_input,
    on_name_entered,
    on_phone_contact_shared,
    on_phone_entered,
)
from bot.keyboards import CANCEL_INPUT, REPLY_SHARE_CONTACT_TEXT
from bot.states import BookingStates
from bot.validation import validate_name, validate_phone
from tests.conftest import (
    current_state,
    make_callback,
    make_contact_message,
    make_message,
)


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
        """Task #40: the phone step shows the "Отмена" button; task #55:
        the step also carries the "Поделиться контактом" reply keyboard."""
        await self._setup(bot, state)
        message = make_message("Иван", bot)

        await on_name_entered(message=message, state=state)

        # the prompt with the inline "Отмена" button...
        prompt = bot.sent_messages()[-2]
        callbacks = [
            btn.callback_data
            for row in prompt.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [CANCEL_INPUT]
        # ...followed by the share-contact reply keyboard (task #55)
        share = bot.sent_messages()[-1]
        buttons = [btn for row in share.reply_markup.keyboard for btn in row]
        assert len(buttons) == 1
        assert buttons[0].text == REPLY_SHARE_CONTACT_TEXT
        assert buttons[0].request_contact is True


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


class TestCancelHandlerRegistration:
    """Task #40 rework: the cancel handler must be registered via StateFilter
    covering both contact input states, not as two AND-ed positional states."""

    @staticmethod
    def _registered_state_filter():
        from aiogram.filters.state import StateFilter

        from bot.handlers import router

        for handler in router.observers["callback_query"].handlers:
            if handler.callback is on_cancel_input:
                for fo in handler.filters:
                    if isinstance(fo.callback, StateFilter):
                        return fo.callback
        return None

    def test_handler_is_registered_on_the_router(self):
        assert self._registered_state_filter() is not None

    def test_filter_is_a_state_filter(self):
        from aiogram.filters.state import StateFilter

        assert isinstance(self._registered_state_filter(), StateFilter)

    def test_filter_covers_name_state(self):
        assert BookingStates.entering_name in self._registered_state_filter().states

    def test_filter_covers_phone_state(self):
        assert BookingStates.entering_phone in self._registered_state_filter().states

    def test_filter_does_not_use_two_and_ed_states(self):
        """Two positional states in a decorator would create an AND condition;
        a single StateFilter must be used instead (review remark)."""
        from aiogram.filters.state import StateFilter

        from bot.handlers import router

        filters = [
            fo.callback
            for handler in router.observers["callback_query"].handlers
            if handler.callback is on_cancel_input
            for fo in handler.filters
        ]
        state_filters = [f for f in filters if isinstance(f, StateFilter)]
        assert len(state_filters) == 1
        assert len(state_filters[0].states) == 2


class TestPhoneContactSharing:
    """Task #55: the phone input step accepts a shared contact.

    The contact message is processed by ``on_phone_contact_shared``:
    the phone number is taken from ``message.contact.phone_number``,
    normalized/validated through ``bot.validation.validate_phone``,
    the reply keyboard is removed with ``ReplyKeyboardRemove`` and the
    confirmation card is shown. Manual text input is preserved.
    """

    async def _setup(self, bot, state):
        await state.set_state(BookingStates.entering_phone)
        await state.update_data(
            service_id="haircut",
            date="2026-01-10",
            time="12:00",
            name="Иван",
        )

    @staticmethod
    def _removed_keyboard_messages(bot):
        return [
            m
            for m in bot.sent_messages()
            if isinstance(m.reply_markup, ReplyKeyboardRemove)
        ]

    async def test_valid_contact_shows_confirmation_card(self, bot, state, repo):
        await self._setup(bot, state)
        message = make_contact_message("+79991234567", bot)

        await on_phone_contact_shared(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.confirming
        assert (await state.get_data())["phone"] == "+79991234567"
        text = bot.last_text()
        assert "+79991234567" in text
        assert "Стрижка" in text
        # nothing is saved before the client confirms (task #36)
        assert repo.get_bookings() == []

    async def test_contact_phone_is_normalized_via_validation(self, bot, state, repo):
        await self._setup(bot, state)
        message = make_contact_message("8 (999) 123-45-67", bot)

        await on_phone_contact_shared(message=message, state=state, repo=repo)

        assert (await state.get_data())["phone"] == validate_phone("89991234567")
        assert (await state.get_data())["phone"] == "+79991234567"

    async def test_contact_keyboard_removed_with_reply_keyboard_remove(self, bot, state, repo):
        await self._setup(bot, state)
        message = make_contact_message("+79991234567", bot)

        await on_phone_contact_shared(message=message, state=state, repo=repo)

        removed = self._removed_keyboard_messages(bot)
        assert len(removed) == 1
        # the removal happens before the confirmation card
        assert bot.sent_messages().index(removed[0]) < len(bot.sent_messages()) - 1

    async def test_invalid_contact_phone_reasks_and_keeps_state(self, bot, state, repo):
        await self._setup(bot, state)
        message = make_contact_message("123", bot)

        await on_phone_contact_shared(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.entering_phone
        assert "phone" not in await state.get_data()
        assert "телефон" in bot.last_text().lower()
        assert repo.get_bookings() == []
        # no confirmation card is produced for an invalid contact
        assert self._removed_keyboard_messages(bot) == []

    async def test_manual_text_input_still_works(self, bot, state, repo):
        """Task #55: typing the phone by hand remains an alternative
        to the "Поделиться контактом" button."""
        await self._setup(bot, state)
        message = make_message("+79991234567", bot)

        await on_phone_entered(message=message, state=state, repo=repo)

        assert await current_state(state) == BookingStates.confirming
        assert (await state.get_data())["phone"] == "+79991234567"
        assert "+79991234567" in bot.last_text()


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
        # task #48: the card carries confirm/cancel plus the "Изменить"
        # button; the per-field edit options are hidden until that press
        assert callbacks[:2] == ["confirm:yes", "confirm:cancel"]
        assert callbacks[2] == "edit:menu"
        assert len(callbacks) == 3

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
