"""Tests for date and time-slot selection steps (stage 3) and the "Назад"
rollback handlers (task #38).
"""

from unittest.mock import MagicMock

from aiogram.types import ReplyKeyboardMarkup

from bot.handlers import (
    cmd_back,
    cmd_book,
    on_back_to_dates,
    on_back_to_services,
    on_cancel_input,
    on_date_chosen,
    on_dates_page,
    on_name_entered,
    on_phone_entered,
    on_service_chosen,
    on_start_book,
    on_time_chosen,
)
from bot.keyboards import (
    BACK_TO_DATES,
    BACK_TO_SERVICES,
    CANCEL_INPUT,
    REPLY_SHARE_CONTACT_TEXT,
    START_BOOK,
)
from bot.repository import BookingRepository, Service
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


async def _to_choosing_date(bot, state, repo):
    """Drive the FSM up to the choosing_date state via the buttons (task #41)."""
    await on_start_book(
        callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
        state=state,
        repo=repo,
    )
    cb_msg = make_message("(kb)", bot)
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, cb_msg), state=state, repo=repo
    )


async def _to_choosing_time(bot, state, repo):
    """Drive the FSM up to the choosing_time state."""
    await _to_choosing_date(bot, state, repo)
    cb_msg = make_message("(kb)", bot)
    await on_date_chosen(
        callback=make_callback("date:2026-01-10", bot, cb_msg),
        state=state,
        repo=repo,
    )


async def _to_entering_name(bot, state, repo):
    """Drive the FSM up to the entering_name state."""
    await _to_choosing_time(bot, state, repo)
    cb_msg = make_message("(kb)", bot)
    await on_time_chosen(
        callback=make_callback("time:10:00", bot, cb_msg), state=state
    )


async def _to_confirming(bot, state, repo):
    """Drive the FSM all the way to the confirmation card."""
    await _to_entering_name(bot, state, repo)
    await on_name_entered(message=make_message("Иван", bot), state=state)
    await on_phone_entered(
        message=make_message("+79991234567", bot), state=state, repo=repo
    )


def _callbacks(keyboard) -> list:
    return [btn.callback_data for row in keyboard.inline_keyboard for btn in row]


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

    async def test_name_step_shows_cancel_button(self, bot, state, repo):
        """Task #40: the name input step is rendered with the "Отмена" button."""
        await self._to_choosing_time(bot, state, repo)

        await on_time_chosen(
            callback=make_callback("time:12:00", bot, make_message("(kb)", bot)),
            state=state,
        )

        edited = bot.edited_messages()[-1]
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [CANCEL_INPUT]


class TestCancelFromNameStep:
    """Task #40: the "Отмена" button on the name step drops the dialog."""

    async def test_cancel_resets_fsm_state(self, bot, state, repo):
        await _to_entering_name(bot, state, repo)

        await on_cancel_input(
            callback=make_callback(
                CANCEL_INPUT, bot, make_message("(kb)", bot)
            ),
            state=state,
        )

        assert await current_state(state) is None
        assert await state.get_data() == {}

    async def test_cancel_informs_user(self, bot, state, repo):
        await _to_entering_name(bot, state, repo)

        await on_cancel_input(
            callback=make_callback(
                CANCEL_INPUT, bot, make_message("(kb)", bot)
            ),
            state=state,
        )

        assert "отменён" in bot.last_text()


class TestPhoneStepContactKeyboard:
    """Task #55: the phone input step is rendered with the "Поделиться
    контактом" reply keyboard; manual text input stays available."""

    @staticmethod
    def _reply_buttons(keyboard):
        return [btn for row in keyboard.keyboard for btn in row]

    async def _to_entering_phone(self, bot, state, repo):
        await _to_entering_name(bot, state, repo)
        await on_name_entered(message=make_message("Иван", bot), state=state)

    async def test_phone_step_shares_contact_reply_keyboard(self, bot, state, repo):
        await self._to_entering_phone(bot, state, repo)

        share = bot.sent_messages()[-1]
        assert isinstance(share.reply_markup, ReplyKeyboardMarkup)
        buttons = self._reply_buttons(share.reply_markup)
        assert len(buttons) == 1
        assert buttons[0].text == REPLY_SHARE_CONTACT_TEXT
        assert buttons[0].request_contact is True

    async def test_phone_prompt_with_cancel_button_is_kept(self, bot, state, repo):
        """Task #40 must survive task #55: the prompt still carries "Отмена"."""
        await self._to_entering_phone(bot, state, repo)

        prompt = bot.sent_messages()[-2]
        assert "телефон" in prompt.text.lower()
        callbacks = [
            btn.callback_data
            for row in prompt.reply_markup.inline_keyboard
            for btn in row
        ]
        assert callbacks == [CANCEL_INPUT]

    async def test_manual_phone_input_completes_the_flow(self, bot, state, repo):
        """Task #55: typing the phone by hand still reaches the card."""
        await self._to_entering_phone(bot, state, repo)

        await on_phone_entered(
            message=make_message("8 (999) 123-45-67", bot),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.confirming
        assert (await state.get_data())["phone"] == "+79991234567"
        assert "+79991234567" in bot.sent_messages()[-1].text

    async def test_back_from_confirming_resends_contact_keyboard(
        self, bot, state, repo
    ):
        """Task #55: /back to the phone step re-offers the contact button."""
        await _to_confirming(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.entering_phone
        share = bot.sent_messages()[-1]
        assert isinstance(share.reply_markup, ReplyKeyboardMarkup)
        buttons = self._reply_buttons(share.reply_markup)
        assert buttons[0].request_contact is True


class TestBackToServicesButton:
    """Task #38: the "Назад" button on the dates step rolls the FSM back."""

    async def test_state_rolls_back_to_services(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)

        await on_back_to_services(
            callback=make_callback(BACK_TO_SERVICES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_service

    async def test_prompt_and_services_keyboard_are_resent(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)

        await on_back_to_services(
            callback=make_callback(BACK_TO_SERVICES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        edited = bot.edited_messages()[-1]
        assert "Выберите услугу" in edited.text
        # the first step has no "Назад" button of its own (task #37)
        assert _callbacks(edited.reply_markup) == [
            "service:haircut",
            "service:beard",
            "service:coloring",
        ]

    async def test_stale_booking_data_is_dropped(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)
        # simulate stale data left over from a deeper step
        await state.set_state(BookingStates.choosing_date)

        await on_back_to_services(
            callback=make_callback(BACK_TO_SERVICES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await state.get_data() == {}


class TestBackToDatesButton:
    """Task #38: the "Назад" button on the time step rolls the FSM back."""

    async def test_state_rolls_back_to_dates(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)

        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date

    async def test_prompt_and_dates_keyboard_are_resent(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)

        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        edited = bot.edited_messages()[-1]
        assert "Выберите дату" in edited.text
        # the dates keyboard carries its own "Назад" button (task #37)
        assert _callbacks(edited.reply_markup) == [
            "date:2026-01-10",
            "date:2026-01-11",
            "dates_page:1",
            BACK_TO_SERVICES,
        ]

    async def test_chosen_date_and_time_are_dropped(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)

        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        # the picked service survives the rollback
        assert await state.get_data() == {"service_id": "haircut"}


class TestBackCommand:
    """Task #38: the /back "Назад" command rolls the dialog back one step."""

    async def test_back_from_choosing_date(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_service
        assert await state.get_data() == {}

    async def test_back_from_choosing_time(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_date
        sent = bot.sent_messages()[-1]
        assert "Выберите дату" in sent.text
        assert BACK_TO_SERVICES in _callbacks(sent.reply_markup)

    async def test_back_from_entering_name(self, bot, state, repo):
        await _to_entering_name(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_time
        sent = bot.sent_messages()[-1]
        assert "Дата: 2026-01-10" in sent.text
        assert "time:10:00" in _callbacks(sent.reply_markup)

    async def test_back_from_entering_phone(self, bot, state, repo):
        await _to_entering_name(bot, state, repo)
        await on_name_entered(message=make_message("Иван", bot), state=state)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.entering_name
        assert "имя" in bot.sent_messages()[-1].text.lower()

    async def test_back_from_confirming_drops_phone(self, bot, state, repo):
        await _to_confirming(bot, state, repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.entering_phone
        assert "phone" not in await state.get_data()
        assert "телефон" in bot.sent_messages()[-1].text.lower()

    async def test_back_on_first_step_keeps_state(self, bot, state, repo):
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)

        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) == BookingStates.choosing_service
        assert "первый шаг" in bot.last_text()

    async def test_back_without_active_dialog(self, bot, state, repo):
        await cmd_back(message=make_message("/back", bot), state=state, repo=repo)

        assert await current_state(state) is None
        assert "/book" in bot.last_text()
