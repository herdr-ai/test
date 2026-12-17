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
    on_booking_master_chosen,
    on_calendar_date,
    on_calendar_month,
    on_cancel_input,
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
from bot.repository import BookingRepository, Master, Service
from bot.states import BookingStates
from tests.conftest import current_state, make_callback, make_message


async def _pick_master(bot, state, repo, master_id="ivan"):
    """Press a master on the selection keyboard (task #57)."""
    await on_booking_master_chosen(
        callback=make_callback(
            f"master:{master_id}", bot, make_message("(kb)", bot)
        ),
        state=state,
        repo=repo,
    )


async def _to_choosing_date(bot, state, repo):
    """Drive the FSM up to the choosing_date state via the buttons (task #41).

    Task #57: the service choice is followed by the master selection, so
    the master of the haircut service (Иван) is picked on the way.
    """
    await on_start_book(
        callback=make_callback(START_BOOK, bot, make_message("(menu)", bot)),
        state=state,
        repo=repo,
    )
    cb_msg = make_message("(kb)", bot)
    await on_service_chosen(
        callback=make_callback("service:haircut", bot, cb_msg), state=state, repo=repo
    )
    await _pick_master(bot, state, repo)


async def _to_choosing_time(bot, state, repo):
    """Drive the FSM up to the choosing_time state.

    Task #58: the date is picked on the inline calendar, so the press is
    a ``cal:date:<date>`` callback.
    """
    await _to_choosing_date(bot, state, repo)
    cb_msg = make_message("(kb)", bot)
    await on_calendar_date(
        callback=make_callback("cal:date:2026-01-10", bot, cb_msg),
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


class TestCalendarDateChosen:
    """Task #58: pressing a day on the inline calendar picks the date."""

    async def test_slots_fetched_from_the_master_schedule(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        spy = MagicMock(wraps=repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_date(
            callback=make_callback("cal:date:2026-01-11", bot, cb_msg),
            state=state,
            repo=spy,
        )

        spy.get_master_slots.assert_called_with("ivan", "2026-01-11")

    async def test_date_saved_and_state_moves_to_time(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_date(
            callback=make_callback("cal:date:2026-01-11", bot, cb_msg),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_time
        assert await state.get_data() == {
            "service_id": "haircut",
            "master_id": "ivan",
            "date": "2026-01-11",
        }

    async def test_shown_slots_are_the_masters_free_ones(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_date(
            callback=make_callback("cal:date:2026-01-11", bot, cb_msg),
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
        # Иван's own slots on 2026-01-11 (10:00 and 14:00), plus the
        # trailing "Назад" button (task #37)
        assert callbacks == [
            "time:10:00",
            "time:14:00",
            "back:dates",
        ]

    async def test_unbookable_date_shows_alert(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        empty_repo = BookingRepository()
        empty_repo.add_service(Service("haircut", "Стрижка", 1500))
        # task #57: the service needs at least one master to be bookable
        empty_repo.add_master(Master("ivan", "Иван", ("haircut",)))
        # the master has no schedule at all, so no date is bookable
        await _to_choosing_date(bot, state, empty_repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_date(
            callback=make_callback("cal:date:2026-03-01", bot, cb_msg),
            state=state,
            repo=empty_repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

    async def test_past_date_is_rejected(self, bot, state, repo):
        """Task #58: a working day in the past is never bookable."""
        from aiogram.methods import AnswerCallbackQuery

        # 2026-01-05 lies before the pinned "today" (2026-01-09)
        repo.add_master_slot("ivan", "2026-01-05", "10:00")
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_date(
            callback=make_callback("cal:date:2026-01-05", bot, cb_msg),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        assert "date" not in await state.get_data()
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True


class TestCalendarMonthNavigation:
    """Task #58: the «/» buttons switch the calendar month."""

    async def test_month_switch_updates_the_calendar(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_month(
            callback=make_callback("cal:month:2026:2", bot, cb_msg),
            state=state,
            repo=repo,
        )

        edited = bot.edited_messages()[-1]
        texts = [btn.text for row in edited.reply_markup.inline_keyboard for btn in row]
        assert "Февраль 2026" in texts
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        # February has no bookable dates for Иван, but both neighbours
        # become reachable
        assert not any(c and c.startswith("cal:date:") for c in callbacks)
        assert "cal:month:2026:1" in callbacks
        assert "cal:month:2026:3" in callbacks

    async def test_month_switch_keeps_fsm_state(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        before = await state.get_data()
        cb_msg = make_message("(kb)", bot)

        await on_calendar_month(
            callback=make_callback("cal:month:2026:2", bot, cb_msg),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        assert await state.get_data() == before

    async def test_invalid_month_shows_alert(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)

        await on_calendar_month(
            callback=make_callback("cal:month:2026:13", bot, cb_msg),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_date
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True


class TestTimeChosen:
    async def _to_choosing_time(self, bot, state, repo):
        await _to_choosing_date(bot, state, repo)
        cb_msg = make_message("(kb)", bot)
        # task #58: the date is picked on the inline calendar
        await on_calendar_date(
            callback=make_callback("cal:date:2026-01-10", bot, cb_msg),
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
            "master_id": "ivan",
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


class TestMasterSelectionStep:
    """Task #57: the master selection step between the service and the date."""

    async def _to_choosing_master(self, bot, state, repo, service="haircut"):
        await cmd_book(message=make_message("/book", bot), state=state, repo=repo)
        await on_service_chosen(
            callback=make_callback(
                f"service:{service}", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

    async def test_service_chosen_moves_to_master_selection(self, bot, state, repo):
        await self._to_choosing_master(bot, state, repo)

        assert await current_state(state) == BookingStates.choosing_master
        assert await state.get_data() == {"service_id": "haircut"}

    async def test_prompt_shows_the_chosen_service(self, bot, state, repo):
        await self._to_choosing_master(bot, state, repo)

        edited = bot.edited_messages()[-1]
        assert "Стрижка — 1500 ₽" in edited.text
        assert "Выберите мастера" in edited.text

    async def test_keyboard_shows_only_masters_of_the_service(self, bot, state, repo):
        await self._to_choosing_master(bot, state, repo, service="beard")

        edited = bot.edited_messages()[-1]
        # only Иван provides the beard service in the default repository,
        # plus the trailing "Назад" button (task #37 rule)
        assert _callbacks(edited.reply_markup) == [
            "master:ivan",
            BACK_TO_SERVICES,
        ]

    async def test_master_chosen_moves_to_dates_and_saves_master(
        self, bot, state, repo
    ):
        await self._to_choosing_master(bot, state, repo)

        await _pick_master(bot, state, repo)

        assert await current_state(state) == BookingStates.choosing_date
        assert await state.get_data() == {
            "service_id": "haircut",
            "master_id": "ivan",
        }
        edited = bot.edited_messages()[-1]
        assert "Мастер: Иван" in edited.text
        assert "Выберите дату" in edited.text
        # task #58: the dates step is rendered as the master's calendar
        callbacks = [
            btn.callback_data
            for row in edited.reply_markup.inline_keyboard
            for btn in row
        ]
        assert "cal:date:2026-01-10" in callbacks
        assert "cal:month:2026:2" in callbacks

    async def test_master_of_another_service_is_rejected(self, bot, state, repo):
        from aiogram.methods import AnswerCallbackQuery

        await self._to_choosing_master(bot, state, repo, service="beard")

        # Семён does not provide the beard service
        await on_booking_master_chosen(
            callback=make_callback(
                "master:semen", bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_master
        assert "master_id" not in await state.get_data()
        answers = [m for m in bot.sent if isinstance(m, AnswerCallbackQuery)]
        assert answers[-1].show_alert is True

    async def test_service_without_masters_is_rejected(self, bot, state):
        from aiogram.methods import AnswerCallbackQuery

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

    async def test_back_button_returns_to_services(self, bot, state, repo):
        await self._to_choosing_master(bot, state, repo)

        await on_back_to_services(
            callback=make_callback(
                BACK_TO_SERVICES, bot, make_message("(kb)", bot)
            ),
            state=state,
            repo=repo,
        )

        assert await current_state(state) == BookingStates.choosing_service
        assert await state.get_data() == {}

    async def test_back_command_from_master_step(self, bot, state, repo):
        await self._to_choosing_master(bot, state, repo)

        await cmd_back(
            message=make_message("/back", bot), state=state, repo=repo
        )

        assert await current_state(state) == BookingStates.choosing_service
        assert await state.get_data() == {}
        assert "Выберите услугу" in bot.sent_messages()[-1].text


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
        # task #58: the dates step comes back as the master's calendar —
        # the clickable callbacks are the month navigation, the bookable
        # days and the "Назад" button of task #37
        assert [c for c in _callbacks(edited.reply_markup) if c] == [
            "cal:month:2026:2",
            "cal:date:2026-01-10",
            "cal:date:2026-01-11",
            "cal:date:2026-01-12",
            BACK_TO_SERVICES,
        ]

    async def test_chosen_date_and_time_are_dropped(self, bot, state, repo):
        await _to_choosing_time(bot, state, repo)

        await on_back_to_dates(
            callback=make_callback(BACK_TO_DATES, bot, make_message("(kb)", bot)),
            state=state,
            repo=repo,
        )

        # the picked service and master survive the rollback
        assert await state.get_data() == {
            "service_id": "haircut",
            "master_id": "ivan",
        }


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
